from __future__ import annotations

from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services.optimizer import EquipmentOptimizer
from gfl2tool.services.remolding_allocation_priority import RemoldingAllocationPriorityStore


def _piece(uid: str, rid: int, option_key: str, factor: str, level: int = 3) -> Remolding:
    return Remolding(
        uid,
        rid,
        "",
        [
            RemoldingSlot(
                "x",
                option_key,
                option_key=option_key,
                factor_type=factor,
                level_contribution=level,
            )
        ],
    )


def test_priority_store_keeps_global_and_formation_orders_separate(tmp_path):
    store = RemoldingAllocationPriorityStore(tmp_path)
    store.set_global_order(["klukai", "lind", "phaethusa"])
    store.set_formation_order(7, ["lind", "klukai"])

    assert store.global_order(["phaethusa", "klukai", "lind"]) == [
        "klukai",
        "lind",
        "phaethusa",
    ]
    assert store.formation_order(7, ["klukai", "lind", "nemesis"]) == [
        "lind",
        "klukai",
        "nemesis",
    ]
    assert store.formation_order(8, ["klukai", "lind"]) == ["klukai", "lind"]


def test_priority_store_reorders_only_selected_global_subset(tmp_path):
    store = RemoldingAllocationPriorityStore(tmp_path)
    store.set_global_order(["a", "b", "c", "d"])
    store.update_global_subset(["c", "a"])
    assert store.global_order(["a", "b", "c", "d"]) == ["c", "a", "b", "d"]


def test_character_priority_routes_better_piece_to_higher_rank_without_breaking_structure(tmp_path):
    # Klukai and Lind share the same remolding slot distribution and Lv.1
    # phenomenon gate.  There are enough physical pieces for both, so swapping
    # user priority should only change who receives the premium sentinel piece.
    pieces = [_piece("premium", 985401, "sentinel_1", "sentinel")]
    pieces.extend(
        _piece(f"s{index}", 985401, "sentinel_2", "sentinel")
        for index in range(7)
    )
    pieces.extend(
        _piece(f"v{index}", 985201, "vanguard_1", "vanguard")
        for index in range(2)
    )
    pieces.extend(
        _piece(f"b{index}", 985101, "bulwark_1", "bulwark")
        for index in range(2)
    )

    def run(order: list[str], filename: str):
        with Repository(tmp_path / filename) as repo:
            repo.replace_remoldings(pieces)
            return EquipmentOptimizer(repo).allocate_remoldings(
                ["klukai", "lind"],
                character_priority_order=order,
                character_level_override=1,
            )

    klukai_first = run(["klukai", "lind"], "klukai-first.db")
    lind_first = run(["lind", "klukai"], "lind-first.db")

    first_by_key = {row["character_key"]: row for row in klukai_first["rows"]}
    second_by_key = {row["character_key"]: row for row in lind_first["rows"]}

    assert first_by_key["klukai"]["allocation_priority"] == 1
    assert first_by_key["lind"]["allocation_priority"] == 2
    assert second_by_key["lind"]["allocation_priority"] == 1
    assert second_by_key["klukai"]["allocation_priority"] == 2

    assert "premium" in {piece["uid"] for piece in first_by_key["klukai"]["pieces"]}
    assert "premium" not in {piece["uid"] for piece in first_by_key["lind"]["pieces"]}
    assert "premium" in {piece["uid"] for piece in second_by_key["lind"]["pieces"]}
    assert "premium" not in {piece["uid"] for piece in second_by_key["klukai"]["pieces"]}

    # Priority must not sacrifice the existing structural goal when both can meet it.
    assert first_by_key["klukai"]["phenomenon_status"]["desired"]["active"] is True
    assert first_by_key["lind"]["phenomenon_status"]["desired"]["active"] is True
    assert second_by_key["klukai"]["phenomenon_status"]["desired"]["active"] is True
    assert second_by_key["lind"]["phenomenon_status"]["desired"]["active"] is True


def test_no_explicit_character_priority_keeps_legacy_result_shape(tmp_path):
    pieces = [
        _piece("s1", 985401, "sentinel_1", "sentinel"),
        _piece("s2", 985401, "sentinel_1", "sentinel"),
        _piece("s3", 985401, "sentinel_1", "sentinel"),
        _piece("s4", 985401, "sentinel_1", "sentinel"),
        _piece("v1", 985201, "vanguard_1", "vanguard"),
        _piece("v2", 985201, "vanguard_1", "vanguard"),
    ]
    with Repository(tmp_path / "legacy.db") as repo:
        repo.replace_remoldings(pieces)
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])

    assert "character_priority_order" not in result
    assert "allocation_priority" not in result["rows"][0]
