"""Developer-only read-only probe after importing local offline bundles into a TEMP folder.

Usage: python tools/verify_offline_data_quality.py /path/to/table.zip /path/to/user.zip
Never bundles, logs or saves imported private account data outside that temporary folder.
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.remote_catalog import RemoteCatalogBootstrap
from gfl2tool.services.data_quality import build_data_quality_snapshot, format_data_quality_snapshot
from gfl2tool.services.optimizer import EquipmentOptimizer


def main(table: Path, account: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="gf2tools-verify-") as folder:
        data_dir = Path(folder)
        service = RemoteCatalogBootstrap(data_dir)
        start = time.perf_counter()
        installed = service.install_offline_package(table)
        t_catalog = time.perf_counter() - start
        with Repository(data_dir / "gf2tools.db") as repo:
            start = time.perf_counter()
            counts = import_user_csv_bundle(repo, account)
            t_import = time.perf_counter() - start
            start = time.perf_counter()
            snapshot = build_data_quality_snapshot(repo)
            t_diag = time.perf_counter() - start
            print("=== program data ===")
            print(installed.message)
            print(format_data_quality_snapshot(snapshot))
            print("=== user counts ===")
            print(counts)
            print(f"=== timings: install={t_catalog:.2f}s import={t_import:.2f}s diagnostics={t_diag:.2f}s ===")
            opt = EquipmentOptimizer(repo)
            for keys in (["nemesis"], ["nemesis", "daiyan"], ["nemesis", "daiyan", "koleda"]):
                start = time.perf_counter()
                plan = opt.allocate_remoldings(keys)
                duration = time.perf_counter() - start
                all_uids = [str(piece["uid"]) for entry in plan["rows"] for piece in entry["pieces"]]
                assert len(all_uids) == len(set(all_uids)), "duplicate remolding UID"
                assert all_uids and all(uu for uu in all_uids)
                print(f"optimizer {len(keys)} dolls: {duration:.3f}s / selected {len(all_uids)} / missing {plan['missing_slots']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
