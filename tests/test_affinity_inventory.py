from __future__ import annotations

import json

from gfl2tool.services.affinity_inventory import AffinityInventoryStore, MAX_AFFINITY_ITEM_QUANTITY


def test_affinity_inventory_round_trip_persists_nonzero_counts(tmp_path):
    store = AffinityInventoryStore(tmp_path / "data")
    store.save({"차세대 RAM": 12, "커플 반지": 3, "게임기": 0})

    assert store.load() == {"차세대 RAM": 12, "커플 반지": 3}
    payload = json.loads(store.path.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert payload["items"] == {"차세대 RAM": 12, "커플 반지": 3}


def test_affinity_inventory_recovers_from_corrupt_file(tmp_path):
    store = AffinityInventoryStore(tmp_path / "data")
    store.path.parent.mkdir(parents=True)
    store.path.write_text("{broken", encoding="utf-8")
    assert store.load() == {}


def test_affinity_inventory_clamps_untrusted_values(tmp_path):
    store = AffinityInventoryStore(tmp_path / "data")
    store.path.parent.mkdir(parents=True)
    store.path.write_text(
        json.dumps({"schema": 1, "items": {"A": -5, "B": 100001, "C": "4", "D": 10000, "": 9}}),
        encoding="utf-8",
    )
    assert store.load() == {"B": MAX_AFFINITY_ITEM_QUANTITY, "C": 4, "D": 10000}
