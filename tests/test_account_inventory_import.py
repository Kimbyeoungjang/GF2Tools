"""Full user ZIP should retain all supported holdings and import transactionally."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import zipfile

import pytest

from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import (
    import_user_csv_bundle, export_user_csv_bundle,
    import_dolls_csv, import_equipment_sidecar_csvs,
)
from gfl2tool.services.tactic_equipment import ImportedEquipmentStore


def _csv(path: Path, columns: list[str], rows: list[list[object]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


def _bundle(root: Path, *, bad_formation: bool = False, bad_item: bool = False) -> Path:
    root.mkdir(exist_ok=True)
    _csv(root / "dolls.csv", ["doll_id", "level", "rank"], [[1008, 60, 6], [1084, 30, 2]])
    _csv(root / "remoldings.csv", ["uid", "stat1", "stat2", "stat3"], [])
    _csv(root / "formations.csv", ["formation_name", "position", "doll_id", "doll_name"], [
        ["1번 제대", "bad" if bad_formation else 1, 1008, "네메시스"],
    ])
    _csv(root / "equipment_dolls.csv", ["doll_id", "weapon_uid", "fixed_key_ids", "common_key_ids", "expansion_key_ids"],
         [[1008, 88, 200101, 91001, 921001]])
    _csv(root / "weapons.csv", ["uid", "item_id", "level", "rank"], [[88, 10001, 60, 6]])
    _csv(root / "attachments.csv", ["uid", "part_id", "packed_stats", "level_raw", "effect_id", "state_raw", "packed_calibration", "weapon_uid"],
         [[21, 120112353, 32049602103587, 9, 1, 0, 7301477172900, 88], [22, 120113353, 0, 0, 0, 1, 0, 0]])
    _csv(root / "common_keys.csv", ["uid", "key_id"], [[101, 91001], [102, 91001], [103, 91002]])
    _csv(root / "items.csv", ["item_id", "quantity"], [[202, 450], [203, -5 if bad_item else 0]])
    (root / "manifest.json").write_text(json.dumps({"schema_id": "gfl2-user-csv-backup", "schema_version": 1}), encoding="utf-8")
    dest = root.parent / (root.name + ".zip")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(root.iterdir()):
            archive.write(item, item.name)
    return dest


def test_full_account_inventory_is_preserved_and_exportable(tmp_path):
    archive = _bundle(tmp_path / "sample")
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        counts = import_user_csv_bundle(repo, archive)
        assert counts["attachments_by_uid"] == 2
        assert counts["common_keys_by_uid"] == 3
        assert counts["items_by_id"] == 2
        imported = ImportedEquipmentStore(repo).load()
        assert len(imported["attachments_by_uid"]) == 2
        assert imported["attachments_by_uid"]["21"]["packed_stats"] == "32049602103587"
        assert imported["attachments_by_uid"]["21"]["weapon_uid"] == 88
        assert imported["common_keys_by_uid"]["102"]["key_id"] == 91001
        assert imported["items_by_id"]["202"]["quantity"] == 450
        assert repo.inventory_summary()["dolls"] == 2
        exported = export_user_csv_bundle(repo, tmp_path / "exported.zip")
        with zipfile.ZipFile(exported) as zf:
            assert {"attachments.csv", "common_keys.csv", "items.csv"}.issubset(zf.namelist())
        with Repository(tmp_path / "import-again" / "gfl2.db") as dst:
            import_user_csv_bundle(dst, exported)
            assert ImportedEquipmentStore(dst).load()["attachments_by_uid"] == imported["attachments_by_uid"]
            assert ImportedEquipmentStore(dst).load()["items_by_id"] == imported["items_by_id"]


def test_bad_optional_dataset_leaves_everything_unchanged(tmp_path):
    archive = _bundle(tmp_path / "invalid-item", bad_item=True)
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        repo.replace_dolls([Doll(1001, "캐롤릭", 40, 3)])
        with pytest.raises(ValueError, match="quantity"):
            import_user_csv_bundle(repo, archive)
        assert [r["doll_id"] for r in repo.rows("dolls")] == [1001]
        assert not ImportedEquipmentStore(repo).path.exists()


def test_later_bad_formation_rolls_back_earlier_dolls(tmp_path):
    archive = _bundle(tmp_path / "invalid-formation", bad_formation=True)
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        repo.replace_dolls([Doll(1001, "캐롤릭", 40, 3)])
        with pytest.raises(ValueError):
            import_user_csv_bundle(repo, archive)
        assert [r["doll_id"] for r in repo.rows("dolls")] == [1001]
        assert repo.inventory_summary()["remoldings"] == 0
        assert not ImportedEquipmentStore(repo).path.exists()


def test_account_import_keeps_user_favorites_and_portraits(tmp_path):
    path = tmp_path / "dolls.csv"
    _csv(path, ["doll_id", "level", "rank"], [[1008, 60, 6]])
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        repo.replace_dolls([Doll(1008, "네메시스", 40, 2)])
        repo.set_doll_favorite(1008, True)
        repo.con.execute("UPDATE dolls SET illustration_path=? WHERE doll_id=1008", ("custom/local.png",))
        repo.con.commit()
        import_dolls_csv(repo, path, replace=True)
        row = repo.rows("dolls")[0]
        assert row["favorite"] == 1
        assert row["illustration_path"] == "custom/local.png"
        assert row["level"] == 60
        assert row["rank"] == 6
        _csv(path, ["doll_id", "level", "rank", "favorite"], [[1008, 60, 6, 0]])
        import_dolls_csv(repo, path, replace=False)
        assert repo.rows("dolls")[0]["favorite"] == 0


def test_equipment_only_csv_refresh_retains_unrelated_account_items(tmp_path):
    archive = _bundle(tmp_path / "sample")
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        import_user_csv_bundle(repo, archive)
        weapons_csv = tmp_path / "new-weapons.csv"
        _csv(weapons_csv, ["uid", "item_id", "level", "rank"], [[111, 10001, 60, 6]])
        import_equipment_sidecar_csvs(repo, weapons_path=weapons_csv)
        assert ImportedEquipmentStore(repo).load()["items_by_id"]["202"]["quantity"] == 450
        assert len(ImportedEquipmentStore(repo).load()["attachments_by_uid"]) == 2


def test_merge_account_import_keeps_prior_snapshot_keys(tmp_path):
    archive = _bundle(tmp_path / "sample")
    with Repository(tmp_path / "main" / "gfl2.db") as repo:
        import_user_csv_bundle(repo, archive)
        store = ImportedEquipmentStore(repo)
        account = store.load()
        account["items_by_id"]["777"] = {"item_id": 777, "quantity": 42}
        store.save(account)
        import_user_csv_bundle(repo, archive, replace=False)
        assert store.load()["items_by_id"]["777"]["quantity"] == 42
