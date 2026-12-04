"""RC13: verify that optimization output reflects immutable physical UID data.

The user corrected the screenshot: 탁류 강화 belongs to Sentinel, not
Vanguard. Do not parse game stats by a visually similar name.
"""
from __future__ import annotations

import copy

import pytest

from gfl2tool import reference
from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services import remolding_cpsat
from gfl2tool.services.optimizer import EquipmentOptimizer, _RemoldingAllocationPlanner


def _inventory():
    return [Remolding(
        f"s{i}", 985401, "",
        [RemoldingSlot("x", "sentinel_1", option_key="sentinel_1", factor_type="sentinel", level_contribution=3)],
    ) for i in range(4)] + [Remolding(
        f"v{i}", 985201, "",
        [RemoldingSlot("x", "vanguard_1", option_key="vanguard_1", factor_type="vanguard", level_contribution=3)],
    ) for i in range(2)]


@pytest.mark.parametrize("tampering", ["score", "primary_factor", "slots", "level_contributions", "remolding_id", "missing_slot"])
def test_cp_sat_tampered_result_never_replaces_physically_verified_data(tmp_path, monkeypatch, tampering):
    monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
    with Repository(tmp_path / "audit.db") as repo:
        repo.replace_remoldings(_inventory())

        def forged(planner, incumbent, **kwargs):
            result = copy.deepcopy(incumbent)
            first = result["nemesis"][0]
            if tampering == "score":
                first["score"] += 100_000_000
            elif tampering == "primary_factor":
                first["primary_factor"] = "support"
            elif tampering == "slots":
                first["slots"] = []
            elif tampering == "level_contributions":
                first["level_contributions"] = {"sentinel_1": 999}
            elif tampering == "remolding_id":
                first["remolding_id"] = 999999
            else:
                result["nemesis"].pop()
            return remolding_cpsat.SolverResult(result, "optimal", True, 0.1)

        monkeypatch.setattr(remolding_cpsat, "solve", forged)
        res = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert len(res["rows"][0]["pieces"]) == 6
        assert {p["uid"] for p in res["rows"][0]["pieces"]} == {
            f"s{i}" for i in range(4)
        } | {f"v{i}" for i in range(2)}
        # Without an exhaustive proof, a rejected solver cannot certify.
        assert res["solver"]["backend"] == "heuristic"
        assert res["solver"]["optimal"] is False
        assert res["solver"]["attempt_status"] == "invalid_solution"


def test_missing_solver_output_cannot_claim_cpsat_certification(tmp_path, monkeypatch):
    with Repository(tmp_path / "missing.db") as repo:
        repo.replace_remoldings(_inventory())
        monkeypatch.setattr(remolding_cpsat, "solve", lambda *a, **k: (
            remolding_cpsat.SolverResult(None, "optimal", True, 0.1)
        ))
        res = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert res["solver"]["backend"] == "exhaustive"
        assert res["solver"]["optimal"] is True


def test_corrected_screenshot_option_factors_are_both_sentinel():
    options = reference.remolding_options()
    assert options["sentinel_1"]["nameKR"] == "공격 강화"
    assert options["sentinel_7"]["nameKR"] == "탁류 강화"
    assert options["vanguard_7"]["nameKR"] == "탁류 강타"
    assert options["sentinel_1"]["factorType"] == options["sentinel_7"]["factorType"] == "sentinel"
    assert options["vanguard_7"]["factorType"] == "vanguard"


def test_solver_optimal_flag_without_completed_phases_is_not_a_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
    # More than the 2,400-state exact oracle limit: certification really
    # depends on a complete CP-SAT solve, not a misleading status string.
    inventory = [Remolding(
        f"s{i}", 985401, "",
        [RemoldingSlot("x", "sentinel_1", option_key="sentinel_1", factor_type="sentinel", level_contribution=3)],
    ) for i in range(20)] + [Remolding(
        f"v{i}", 985201, "",
        [RemoldingSlot("x", "vanguard_1", option_key="vanguard_1", factor_type="vanguard", level_contribution=3)],
    ) for i in range(10)]
    with Repository(tmp_path / "uncertified.db") as repo:
        repo.replace_remoldings(inventory)
        monkeypatch.setattr(remolding_cpsat, "solve", lambda planner, incumbent, **kwargs:
            remolding_cpsat.SolverResult(copy.deepcopy(incumbent), "optimal", True, 0.01, 1, 5))
        res = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert res["solver"]["backend"] == "cp-sat"
        assert res["solver"]["status"] == "feasible"
        assert res["solver"]["optimal"] is False


def test_solver_missing_allocation_never_uses_cpsat_backend_for_large_problem(tmp_path, monkeypatch):
    monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
    inventory = [Remolding(
        f"s{i}", 985401, "",
        [RemoldingSlot("x", "sentinel_1", option_key="sentinel_1", factor_type="sentinel", level_contribution=3)],
    ) for i in range(20)] + [Remolding(
        f"v{i}", 985201, "",
        [RemoldingSlot("x", "vanguard_1", option_key="vanguard_1", factor_type="vanguard", level_contribution=3)],
    ) for i in range(10)]
    with Repository(tmp_path / "missing_large.db") as repo:
        repo.replace_remoldings(inventory)
        monkeypatch.setattr(remolding_cpsat, "solve", lambda *args, **kwargs:
            remolding_cpsat.SolverResult(None, "optimal", True, 0.01, 5, 5))
        res = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert res["solver"]["backend"] == "heuristic"
        assert res["solver"]["status"] == "invalid_solution"
        assert res["solver"]["optimal"] is False
