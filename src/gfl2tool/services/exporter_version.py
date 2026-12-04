"""Detect legacy GFL2 CSV Exporter bundles without altering their import path.

The public CSV schema stays at version 1: it is NOT an Exporter version.
An optional account CSV may be absent because a packet was not collected, so
an explicit exporter_version takes precedence over the presence of extra CSVs.
"""
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

EXPORTER_RELEASES_URL = "https://github.com/Kimbyeoungjang/GF2-csv_exporter/releases"
_MINIMUM = (1, 6, 0)
_VERSION = re.compile(r"^[vV]?(\d+)\.(\d+)(?:\.(\d+))?(?:[._-].*)?$", re.ASCII)
_MAX_MANIFEST = 1_048_576


@dataclass(frozen=True)
class ExporterBundleVersion:
    is_exporter: bool
    legacy: bool
    version: str | None
    reason: str


def _version_tuple(value: str) -> tuple[int, int, int] | None:
    match = _VERSION.fullmatch(value.strip())
    return (int(match[1]), int(match[2]), int(match[3] or 0)) if match else None


def inspect_exporter_bundle(path: str | Path) -> ExporterBundleVersion:
    """Read only ZIP directory/manifest; refuse to guess on invalid archives."""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if not {"dolls.csv", "manifest.json"}.issubset(names):
            return ExporterBundleVersion(False, False, None, "not-exporter")
        info = archive.getinfo("manifest.json")
        if info.file_size > _MAX_MANIFEST:
            raise ValueError("Exporter manifest 크기가 너무 큽니다.")
        with archive.open(info) as stream:
            data = stream.read(_MAX_MANIFEST + 1)
        if len(data) > _MAX_MANIFEST:
            raise ValueError("Exporter manifest 크기가 너무 큽니다.")
        manifest = json.loads(data.decode("utf-8-sig"))
        if not isinstance(manifest, dict) or manifest.get("schema_id") not in {
            "gfl2-user-csv-backup", "gfl2-user-csv-bundle"
        }:
            return ExporterBundleVersion(False, False, None, "not-exporter")
        if type(manifest.get("account_data_contract")) is int and manifest["account_data_contract"] in (35, 36):
            return ExporterBundleVersion(True, False, str(manifest.get("exporter_version") or "") or None, f'v{manifest["account_data_contract"]}')
        if not {"remoldings.csv", "formations.csv"}.issubset(names):
            return ExporterBundleVersion(False, False, None, "not-exporter")
        version = str(manifest.get("exporter_version") or "").strip()
        parsed = _version_tuple(version) if version else None
        if parsed is not None:
            return ExporterBundleVersion(True, parsed < _MINIMUM, version, "version")
        if "account_status.csv" in names or manifest.get("account_csv_files"):
            return ExporterBundleVersion(True, False, None, "per-topic-csv")
        return ExporterBundleVersion(True, True, None, "legacy-8-csv")
