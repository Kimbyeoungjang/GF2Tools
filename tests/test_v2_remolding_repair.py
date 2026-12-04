"""RC14: phenomenon priority, bounded two-slot repair and residual reuse."""
from itertools import combinations
import random

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services.optimizer import EquipmentOptimizer, _RemoldingAllocationPlanner
from test_v109_exact_optimizer import _piece


def planner_for(repo, *, priority=None):
    planner = _RemoldingAllocationPlanner(
        EquipmentOptimizer(repo), ["nemesis"], priority_factors=priority,
        priority_multiplier=3, targets_by_character={}, priority_character_keys=None,
        character_priority_order=None, character_level_override=60, should_cancel=None,
    )
    planner._prepare_targets()
    planner._prepare_inventory()
    planner._prepare_phenomenon_goals()
    planner._prepare_scores()
    return planner


def metric(planner, allocation):
    return planner._allocation_metric(allocation, *planner._status_summaries(allocation))


def test_factor_preference_keeps_phenomenon_component(tmp_path):
    with Repository(tmp_path / "priority.db") as repo:
        repo.replace_remoldings([_piece("a", "sentinel", [("sentinel_1", 3)])])
        plain = planner_for(repo)
        priority = planner_for(repo, priority={"nemesis": {"sentinel"}})
        piece = plain.piece_rows[0]
        def value(p):
            return p._evaluate_resource(("nemesis", 0), piece, "sentinel", {}, {}, explain=False)
        raw = plain.score_cache["nemesis"]["a"]["score"]
        assert raw > 0
        assert value(plain) > 1e9
        assert value(priority) == pytest.approx(value(plain) + raw * 2, abs=0.01, rel=0)
        allocated = [plain._scored_resource("nemesis", piece, 1)]
        totals = tuple(plain._allocated_contributions(allocated, field) for field in ("level_contributions", "factor_contributions"))
        kwargs = dict(allocated=allocated, explain=True)
        assert plain._evaluate_resource(("nemesis", 1), piece, "sentinel", {}, {}, **kwargs) == plain._evaluate_resource(
            ("nemesis", 1), piece, "sentinel", {}, {}, current_totals=totals, **kwargs)


def plateau_inventory():
    rng = random.Random(106)
    result = []
    for factor, count in (("sentinel", 8), ("vanguard", 4)):
        for i in range(count):
            choices = [(k, rng.randint(1, 3)) for k in rng.sample(
                ["sentinel_1", "sentinel_2", "sentinel_5", "vanguard_1", "vanguard_2", "bulwark_14", "support_5"], 3)]
            result.append(_piece(f"{factor[0]}{i}", factor, choices))
    return result


def test_pair_repair_escapes_single_replacement_plateau(tmp_path):
    with Repository(tmp_path / "plateau.db") as repo:
        repo.replace_remoldings(plateau_inventory())
        p = planner_for(repo)
        initial = {"nemesis": [p._scored_resource("nemesis", row, i + 1)
            for factor, count in (("sentinel", 4), ("vanguard", 2))
            for i, row in enumerate(p.pieces_by_factor[factor][:count])]}
        before = p._saturation_rebalance(initial)
        assert not p._status_summaries(before)[0]["nemesis"]["desired"]["active"]
        before_ids = {r["uid"] for r in before["nemesis"]}
        for i, old in enumerate(before["nemesis"]):
            for row in p.pieces_by_factor[old["primary_factor"]]:
                if row["uid"] not in before_ids:
                    trial = list(before["nemesis"])
                    trial[i] = p._scored_resource("nemesis", row, old["factor_slot"])
                    assert not p._status_summaries({"nemesis": trial})[0]["nemesis"]["desired"]["active"]
        after = p._paired_phenomenon_rebalance(before)
        assert p._status_summaries(after)[0]["nemesis"]["desired"]["active"]
        assert metric(p, after) > metric(p, before)
        assert p._valid_allocation(after)
        assert len(before_ids - {r["uid"] for r in after["nemesis"]}) == 2
        assert {r["uid"] for r in before["nemesis"]} == before_ids
        # Independent enumeration of all 420 physical sets for this inventory.
        oracle = max(metric(p, {"nemesis": [p._scored_resource("nemesis", r, i + 1)
            for i, r in enumerate((*s, *v))]})
            for s in combinations(p.pieces_by_factor["sentinel"], 4)
            for v in combinations(p.pieces_by_factor["vanguard"], 2))
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"], character_level_override=60)
        assert result["solver"]["optimal"]
        assert metric(p, {"nemesis": result["rows"][0]["pieces"]}) == oracle
        # Cancelling repair cannot mutate the input allocation.
        p.should_cancel = lambda: True
        with pytest.raises(InterruptedError):
            p._paired_phenomenon_rebalance(before)
        assert {r["uid"] for r in before["nemesis"]} == before_ids
