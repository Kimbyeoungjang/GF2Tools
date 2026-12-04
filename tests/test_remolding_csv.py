import csv
from pathlib import Path

from gfl2tool.models import Remolding
from gfl2tool.repository import Repository
from gfl2tool.services.remolding_csv import REMOLDING_CSV_FIELDS, export_remoldings_csv


def test_remolding_csv_matches_declared_interchange_stat_splitting(tmp_path):
    with Repository(tmp_path / "logger.db") as repo:
        repo.replace_remoldings([
            Remolding("900000000000000010", 985401, "11 22 33 44 55 66 01", []),
            Remolding("42", 985401, "aa bb cc 01 dd ee ff 11 22 33", []),
        ])
        out = tmp_path / "gfl2logger_remoldings_test.csv"
        assert export_remoldings_csv(repo, out) == 2

    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # utf-8-sig, same as logger
    with out.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == REMOLDING_CSV_FIELDS
        rows = {row["uid"]: row for row in reader}
    assert rows["U900000000000000010"] == {
        "uid": "U900000000000000010",
        "stat1": "11 22 33",
        "stat2": "44 55 66",
        "stat3": "",
    }
    assert rows["U42"] == {
        "uid": "U42",
        "stat1": "aa bb cc",
        "stat2": "dd ee ff",
        "stat3": "11 22 33",
    }
