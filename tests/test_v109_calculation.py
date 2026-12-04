"""RC9 mathematical consistency and the single/multi allocation contract."""
from __future__ import annotations

import json
import math

import pytest

from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services.optimizer import EquipmentOptimizer, _piece_factor
from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService
from gfl2tool import reference


def _piece(uid: str, factor: str, entries: list[tuple[str, int]]) -> Remolding:
    rid = {"sentinel": 985401, "vanguard": 985201}[factor]
    return Remolding(uid, rid, "", [
        RemoldingSlot("x", key, option_key=key, level_contribution=level)
        for key, level in entries
    ])


def test_single_recommendation_prioritizes_flower_over_a_higher_raw_score(tmp_path):
    """A piece of modest utility must still win when it completes a feasible gate."""
    pieces = [
        _piece(f"s{i}", "sentinel", [("sentinel_1", 3), ("sentinel_5", 3), ("support_5", 1)])
        for i in range(4)
    ]
    pieces.append(_piece("gate", "sentinel", [("sentinel_1", 3), ("bulwark_14", 3)]))
    pieces.extend([
        _piece("v1", "vanguard", [("vanguard_1", 3), ("vanguard_5", 1)]),
        _piece("v2", "vanguard", [("vanguard_1", 3), ("vanguard_5", 1)]),
    ])
    with Repository(tmp_path / "math.db") as repo:
        repo.replace_remoldings(pieces)
        opt = EquipmentOptimizer(repo)
        svc = opt.recommendation
        raw_scored = svc.score_owned_remoldings("nemesis")
        by_factor: dict[str, list[dict]] = {}
        for row in raw_scored:
            factor = _piece_factor(row["remolding_id"], row["slots"])
            by_factor.setdefault(str(factor), []).append(row)
        old_selection = [
            piece
            for rule in svc.get_character("nemesis")["slotDistribution"]
            for piece in by_factor.get(rule["factorType"], [])[:rule["count"]]
        ]
        assert svc.phenomenon_status("nemesis", old_selection)["flower"]["active"] is False
        new = opt.best_remolding_set("nemesis")
        assert new["phenomenon_status"]["flower"]["active"] is True
        assert "gate" in [p["uid"] for p in new["pieces"]]
        assert len({p["uid"] for p in new["pieces"]}) == 6
        assert all("components" in slot for piece in new["pieces"] for slot in piece["slots"])
        # The full allocation function must evaluate an identical single-doll gate.
        combined = opt.allocate_remoldings(
            ["nemesis"], targets_by_character={"nemesis": svc.get_target_profile("nemesis")}
        )
        assert {p["uid"] for p in new["pieces"]} == {
            p["uid"] for p in combined["rows"][0]["pieces"]
        }
        without_gate = opt.best_remolding_set("nemesis", excluded_uids={"gate"})
        assert "gate" not in [p["uid"] for p in without_gate["pieces"]]
        assert without_gate["phenomenon_status"]["flower"]["active"] is False


def test_single_recommendation_respects_level_override(tmp_path):
    with Repository(tmp_path / "level.db") as repo:
        result = EquipmentOptimizer(repo).best_remolding_set("nemesis", character_level_override=30)
        assert result["character_level"] == 30
        assert result["phenomenon_status"]["desired_stage"] == "꽃봉오리"


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -float("inf"), 100.0])
def test_nonfinite_and_out_of_range_score_multipliers_rejected(tmp_path, invalid):
    with Repository(tmp_path / "score.db") as repo:
        svc = RemoldingRecommendationService(repo)
        original = svc.get_score_config()
        proposed = svc.get_score_config()
        proposed["multipliers"]["tag_rank"] = invalid
        with pytest.raises(ValueError, match="배수"):
            svc.save_score_config(proposed)
        assert svc.get_score_config() == original


def test_invalid_saved_score_config_falls_back_to_defaults(tmp_path):
    with Repository(tmp_path / "score.db") as repo:
        repo.con.execute("INSERT INTO remolding_score_settings(id,config_json,updated_at) VALUES(1,?,?)",
                         (json.dumps({"grades": {"S": "Infinity"}, "multipliers": {"tag_rank": float("nan"), "base_rank": 2}}, allow_nan=True), "now"))
        repo.con.commit()
        svc = RemoldingRecommendationService(repo)
        cfg = svc.get_score_config()
        assert cfg["grades"]["S"] == svc.default_score_config()["grades"]["S"]
        assert cfg["multipliers"]["tag_rank"] == 1.0
        assert cfg["multipliers"]["base_rank"] == 2.0
        assert math.isfinite(svc.score_option("nemesis", "sentinel_1")["score"])


def test_reference_flower_requirements_sum_to_29_and_slot_counts_to_six():
    rules = reference.remolding_rules()
    for raw in rules["imagoforms"]:
        assert sum(raw["slotCounts"]) == 6
        assert sum(raw["values"][-1]) == 29
    for raw in rules["characters"]:
        assert sum(raw["phenomenonStages"]["꽃"].values()) == 29
