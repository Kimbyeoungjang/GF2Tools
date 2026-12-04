"""Ordinary and combined keys are separate Table datasets but one user CSV."""
from __future__ import annotations

import json

from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
from gfl2tool.repository import Repository


def test_combined_keys_from_table_are_resolved_in_user_common_key_inventory(tmp_path):
    api = tmp_path / "site" / "api" / "v1"
    api.mkdir(parents=True)
    datasets = {
        "dolls": [{"id": 1008, "name_ko": "네메시스"}],
        "weapons": [{"id": 10001, "name_ko": "폴터가이스트"}],
        "common_keys": [{"id": 91001, "name_ko": "공용키·확인", "category_ko": "공용키"}],
        "combined_keys": [{"id": 911034, "name_ko": "결합키·캐러멜 하트", "category_ko": "결합키"}],
        "unique_keys": [],
        "expansion_keys": [],
        "remolding": [],
    }
    for name, items in datasets.items():
        (api / f"{name}.json").write_text(
            json.dumps({"schema_version": 1, "count": len(items), "items": items}, ensure_ascii=False),
            encoding="utf-8",
        )
    catalog_service = RemoteCatalogBootstrap(tmp_path / "data")
    equipment = catalog_service._normalized_reference_payloads(tmp_path / "site")["tactic_equipment_catalog.json"]
    index = {row["id"]: row for row in equipment["common_keys"]}
    assert index[91001]["name"] == "공용키·확인"
    assert index[911034]["name"] == "결합키·캐러멜 하트"
    assert index[911034]["source"] == "결합키"
    with Repository(tmp_path / "data" / "gfl2.db") as repo:
        ImportedEquipmentStore(repo).save({
            "schema": 1, "dolls": {"1008": {"common_key_ids": [91001, 911034]}},
            "weapons_by_uid": {},
        })
        resolved = ImportedEquipmentStore(repo).resolve(equipment)
        names = [row["name"] for row in resolved["dolls"]["1008"]["common_keys"]]
        assert names == ["공용키·확인", "결합키·캐러멜 하트"]


def test_legacy_table_without_combined_keys_remains_compatible(tmp_path):
    api = tmp_path / "site" / "api" / "v1"
    api.mkdir(parents=True)
    for name in ("dolls", "weapons", "common_keys", "unique_keys", "expansion_keys", "remolding"):
        entries = [{"id": 1, "name_ko": name}] if name in {"dolls", "weapons"} else []
        (api / f"{name}.json").write_text(json.dumps({"count": len(entries), "items": entries}), encoding="utf-8")
    catalog = RemoteCatalogBootstrap(tmp_path / "data")
    catalog._validate_core_site(tmp_path / "site")
    equipment = catalog._normalized_reference_payloads(tmp_path / "site")["tactic_equipment_catalog.json"]
    assert equipment["common_keys"] == []


def test_existing_cached_table_adds_missing_combined_names_without_resync(tmp_path):
    from gfl2tool import reference
    from gfl2tool.services.tactic_equipment import TacticEquipmentCatalog

    data = tmp_path / "data"
    reference_dir = data / "reference_data"
    reference_dir.mkdir(parents=True)
    old_catalog = {
        "schema": 1, "weapons": [],
        "common_keys": [{"id": 91001, "name": "공용키", "source": "GF2Tools"}],
        "fixed_keys": [], "expansion_keys": [],
    }
    original_bytes = json.dumps(old_catalog, ensure_ascii=False)
    (reference_dir / "tactic_equipment_catalog.json").write_text(original_bytes, encoding="utf-8")
    site = data / "remote-api-cache" / "site" / "api" / "v1"
    site.mkdir(parents=True)
    (site / "combined_keys.json").write_text(json.dumps({"items": [
        {"id": 911034, "name_ko": "결합키·캐러멜 하트", "category_ko": "결합키"}
    ]}, ensure_ascii=False), encoding="utf-8")
    try:
        with Repository(data / "gfl2.db") as repo:
            merged = TacticEquipmentCatalog(repo).load()
            keys = {int(row["id"]): row["name"] for row in merged["common_keys"]}
            assert keys == {91001: "공용키", 911034: "결합키·캐러멜 하트"}
            assert (reference_dir / "tactic_equipment_catalog.json").read_text(encoding="utf-8") == original_bytes
    finally:
        reference.configure_override_root(None)
