import csv
import io
import zipfile

import pytest

from gfl2tool.services.account_snapshot_diff import compare_user_csv_bundles, format_snapshot_diff


def _bundle(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for name, (fields, rows) in files.items():
            text = io.StringIO()
            writer = csv.DictWriter(text, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
            zf.writestr(name, text.getvalue())


def test_comparison_does_not_assume_missing_csv_is_empty(tmp_path):
    a, b = tmp_path / "old.zip", tmp_path / "new.zip"
    _bundle(a, {"dolls.csv": (["doll_id"], [{"doll_id": 10}, {"doll_id": 11}]),
                "items.csv": (["item_id", "quantity"], [{"item_id": 100, "quantity": 5}])})
    _bundle(b, {"dolls.csv": (["doll_id"], [{"doll_id": 11}, {"doll_id": 12}]),
                "items.csv": (["item_id", "quantity"], [{"item_id": 100, "quantity": 0}, {"item_id": 101, "quantity": 3}])})
    result = compare_user_csv_bundles(a, b)
    assert result["rows"][0] == {"label": "보유 인형", "available": True, "before": 2, "after": 2, "added": 1, "removed": 1}
    assert result["rows"][1]["available"] is False
    assert {row["item_id"]: row["change"] for row in result["item_changes"]} == {100: -5}
    assert result["item_only_after"] == [101]
    assert "한쪽에만 기록" in format_snapshot_diff(result)
    assert "한쪽 ZIP" in format_snapshot_diff(result)


def test_snapshot_diff_rejects_duplicate_ids(tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    _bundle(a, {"dolls.csv": (["doll_id"], [{"doll_id": 7}, {"doll_id": 7}])})
    _bundle(b, {"dolls.csv": (["doll_id"], [{"doll_id": 8}])})
    with pytest.raises(ValueError, match="중복"):
        compare_user_csv_bundles(a, b)


def test_snapshot_diff_with_one_only_file_is_explicit(tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    _bundle(a, {"weapons.csv": (["uid"], [{"uid": 20}])})
    _bundle(b, {"items.csv": (["item_id", "quantity"], [{"item_id": 1, "quantity": 5}])})
    result = compare_user_csv_bundles(a, b)
    assert all(not row["available"] for row in result["rows"])
    assert "두 ZIP의 items.csv" in format_snapshot_diff(result)
