"""CP-SAT safety gates; full solver-specific tests run when OR-Tools is installed."""
from __future__ import annotations

import pytest

from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services import remolding_cpsat
from gfl2tool.services.optimizer import EquipmentOptimizer, _RemoldingAllocationPlanner


def _inventory():
    return [Remolding(
        f"s{i}", 985401, "",
        [RemoldingSlot("x", "sentinel_1", option_key="sentinel_1",
                      factor_type="sentinel", level_contribution=3)],
    ) for i in range(4)] + [Remolding(
        f"v{i}", 985201, "",
        [RemoldingSlot("x", "vanguard_1", option_key="vanguard_1",
                      factor_type="vanguard", level_contribution=3)],
    ) for i in range(2)]


def test_without_optional_backend_keeps_working_and_labels_small_proof(tmp_path, monkeypatch):
    with Repository(tmp_path / "remold.db") as repo:
        repo.replace_remoldings(_inventory())
        monkeypatch.setattr(remolding_cpsat, "solve", lambda *a, **k: remolding_cpsat.SolverResult(None, "unavailable", False, 0))
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert result["solver"]["backend"] == "exhaustive"
        assert result["solver"]["optimal"] is True
        assert len(result["rows"][0]["pieces"]) == 6


def test_invalid_certified_solution_is_not_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
    def malicious(planner, incumbent, **kwargs):
        first = next(iter(incumbent["nemesis"]))
        duplicate = {"nemesis": [first, first]}
        return remolding_cpsat.SolverResult(duplicate, "optimal", True, 0.1)
    with Repository(tmp_path / "invalid.db") as repo:
        repo.replace_remoldings(_inventory())
        monkeypatch.setattr(remolding_cpsat, "solve", malicious)
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert len(result["rows"][0]["pieces"]) == 6
        assert result["solver"]["backend"] == "heuristic"
        assert result["solver"]["status"] == "invalid_solution"
        assert result["solver"]["optimal"] is False
        assert result["solver"]["attempt_status"] == "invalid_solution"


def test_solver_callback_cancel_is_immediate_when_uninstalled():
    with pytest.raises(InterruptedError):
        remolding_cpsat.solve(None, {}, should_cancel=lambda: True)


@pytest.mark.skipif(not remolding_cpsat.available(), reason="OR-Tools not installed in this test environment")
def test_cpsat_matches_exact_small_oracle(tmp_path, monkeypatch):
    with Repository(tmp_path / "solvable.db") as repo:
        repo.replace_remoldings(_inventory())
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert result["solver"]["optimal"] is True
        assert result["solver"]["status"] == "optimal"
        monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
        actual = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert actual["solver"]["backend"] == "cp-sat"
        assert actual["solver"]["optimal"] is True


@pytest.mark.skipif(not remolding_cpsat.available(), reason="OR-Tools not installed in this test environment")
def test_cpsat_preserves_uid_uniqueness_on_two_dolls(tmp_path):
    with Repository(tmp_path / "two.db") as repo:
        repo.replace_remoldings(_inventory())
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis", "daiyan"])
        uids = [p["uid"] for row in result["rows"] for p in row["pieces"]]
        assert len(uids) == len(set(uids))


def test_solver_build_failure_keeps_valid_allocation(tmp_path, monkeypatch):
    monkeypatch.setattr(_RemoldingAllocationPlanner, "_exact_small_improvement", lambda self, a: a)
    with Repository(tmp_path / "failure.db") as repo:
        repo.replace_remoldings(_inventory())
        def broken(*args, **kwargs):
            raise ValueError("broken model")
        monkeypatch.setattr(remolding_cpsat, "solve", broken)
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert len(result["rows"][0]["pieces"]) == 6
        assert result["solver"]["backend"] == "heuristic"
        assert result["solver"]["status"] == "model_error"
        assert result["solver"]["optimal"] is False
        assert result["solver"]["attempt_status"] == "model_error"
