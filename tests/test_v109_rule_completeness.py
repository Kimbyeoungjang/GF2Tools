"""Distinguish verified remolding equations from provisional Doll slot suggestions.

No personal CSV is bundled into the project: real-input regression is optional
and accepts a path supplied only at test time (GF2TEST_USER_BUNDLE).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from gfl2tool import reference
from gfl2tool.models import Doll, Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.optimizer import EquipmentOptimizer
from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService


NEW_DOLLS = {
    1080: ("아스테리아", "Assist", "support"),
    1081: ("이글레타", "Suppress", "sentinel"),
    1082: ("세실리아", "Suppress", "sentinel"),
    1083: ("에이전트", "Suppress", "sentinel"),
    1084: ("콜펜·도플갱어", "Assist", "support"),
}


def _simulate_updated_table(monkeypatch):
    # This mirrors the name/role fields in Table 3.0.5388v2. The Table JSON
    # is not copied into the shipped test suite.
    catalog = dict(reference.program_dolls())
    for did, (name, duty, _) in NEW_DOLLS.items():
        catalog[did] = {
            "id": did, "name_ko": name, "resource_name": f"Future{did}SSR",
            "duty_code": duty,
        }
    monkeypatch.setattr(reference, "program_dolls", lambda: catalog)


def _pieces():
    # 5 future Dolls use provisional families: 3 x (S4,V2), 2 x (Sup4,B2).
    out = []
    for code, count, rid, option in (
        ("s", 12, 985401, "sentinel_1"),
        ("v", 6, 985201, "vanguard_1"),
        ("u", 8, 985301, "support_1"),
        ("b", 4, 985101, "bulwark_1"),
    ):
        for i in range(count):
            out.append(Remolding(f"{code}{i}", rid, "", [
                RemoldingSlot("", option, option_key=option, level_contribution=3)
            ]))
    return out


def test_pre_release_five_can_allocate_without_fake_flower_proof(tmp_path, monkeypatch):
    _simulate_updated_table(monkeypatch)
    with Repository(tmp_path / "premature.db") as repo:
        repo.replace_dolls([Doll(did, name, 60, 0) for did,(name,_,_) in NEW_DOLLS.items()])
        repo.replace_remoldings(_pieces())
        rec = RemoldingRecommendationService(repo)
        for did,(_,_,factor) in NEW_DOLLS.items():
            key = f"doll_{did}"
            char = rec.get_character(key)
            assert char["dollType"] == factor
            assert char["profileSource"] == "role_fallback"
            assert sum(x["count"] for x in char["slotDistribution"]) == 6
            assert rec.phenomenon_requirements(key) == {}
            state = rec.phenomenon_status(key, [], character_level=60)
            assert state["requirements_known"] is False
            assert state["desired"]["active"] is False
        result = EquipmentOptimizer(repo).allocate_remoldings([f"doll_{i}" for i in NEW_DOLLS])
        assert len(result["rows"]) == 5
        assert result["missing_slots"] == 0
        uids = [str(p["uid"]) for row in result["rows"] for p in row["pieces"]]
        assert len(uids) == 30 == len(set(uids))
        assert result["solver"]["rules_complete"] is False
        assert result["solver"]["optimal"] is False
        assert set(result["solver"]["unverified_characters"]) == {
            f"doll_{did}" for did in NEW_DOLLS
        }


def test_unknown_role_must_be_configured_not_silent_empty_success(tmp_path, monkeypatch):
    catalog = dict(reference.program_dolls())
    catalog[1199] = {"id": 1199, "name_ko": "미확인 인형", "resource_name": "UnknownRoleSSR"}
    monkeypatch.setattr(reference, "program_dolls", lambda: catalog)
    with Repository(tmp_path / "manual.db") as repo:
        repo.replace_dolls([Doll(1199, "미확인 인형", 60, 0)])
        repo.replace_remoldings(_pieces())
        rec = RemoldingRecommendationService(repo)
        assert rec.get_character("doll_1199")["slotDistribution"] == []
        with pytest.raises(ValueError, match="장착 칸 구성"):
            EquipmentOptimizer(repo).allocate_remoldings(["doll_1199"])
        rec.save_character_profile("doll_1199", slot_counts={"support": 4, "bulwark": 2}, doll_type="support")
        result = EquipmentOptimizer(repo).allocate_remoldings(["doll_1199"])
        assert len(result["rows"][0]["pieces"]) == 6
        assert result["solver"]["rules_complete"] is False
        assert result["solver"]["optimal"] is False


def test_exact_florence_five_team_requirements_are_independently_consistent(tmp_path):
    # The exact thresholds come from the supplied remolding_rules.json, not
    # the generic class fallback. Verify the arithmetic without GUI/OCR.
    required = {
        "mityl": {"sentinel": 18, "vanguard": 6, "bulwark": 5},
        "ots_14": {"sentinel": 18, "vanguard": 8, "bulwark": 3},
        "florence": {"support": 15, "bulwark": 9, "sentinel": 5},
        "liushih": {"sentinel": 18, "vanguard": 6, "bulwark": 5},
        "springfield": {"support": 18, "bulwark": 8, "sentinel": 3},
    }
    with Repository(tmp_path / "thresholds.db") as repo:
        rec = RemoldingRecommendationService(repo)
        for key, target in required.items():
            assert rec.phenomenon_requirements(key)["꽃"] == target
            assert sum(target.values()) == 29
        # Corrected visual reading: the displayed Sentinel part has both
        # 공격 강화 +3 and 탁류 강화 +3 (NOT 탁류 강타 +3). It therefore
        # contributes six Sentinel levels, and Flower was already active.
        displayed_fl = {"support": 17, "bulwark": 9, "sentinel": 6}
        assert all(displayed_fl.get(f, 0) >= need for f, need in required["florence"].items())
        # Counterfactual: misreading the second roll as Vanguard creates
        # the erroneous 2-level Sentinel shortage in the earlier report.
        incorrectly_read = dict(displayed_fl, sentinel=displayed_fl["sentinel"] - 3)
        missing = {f: max(0, need - incorrectly_read.get(f, 0))
                   for f, need in required["florence"].items()}
        assert missing == {"support": 0, "bulwark": 0, "sentinel": 2}


def test_every_published_flower_total_29_and_stages_are_monotonic():
    rec = RemoldingRecommendationService()
    chars = reference.remolding_characters()
    exceptions=[]
    order = list(rec.rules["phenomenon_stage_order"])
    for key,char in chars.items():
        stages = rec.phenomenon_requirements(key)
        assert sum(stages["꽃"].values()) == 29
        previous = {}
        for stage in order:
            for factor,level in stages.get(stage, {}).items():
                if int(level) < previous.get(factor,0):
                    exceptions.append((key, stage, factor))
            previous.update(stages.get(stage, {}))
    assert exceptions == []
    # Corrected using the independently published GFL2 client-derived Basti
    # table (game 3.0.5389), whereas the old bundled rule had 6/2 and 8/5.
    basti = rec.phenomenon_requirements("basti")
    assert basti["배아"] == {"support": 5, "sentinel": 2}
    assert basti["떡잎"] == {"support": 8, "sentinel": 3}


USER_BUNDLE = os.getenv("GF2TEST_USER_BUNDLE", "")
@pytest.mark.skipif(not USER_BUNDLE or not Path(USER_BUNDLE).is_file(), reason="external private CSV not provided")
def test_actual_user_bundle_five_doll_recompute(tmp_path):
    keys = ["mityl", "ots_14", "florence", "liushih", "springfield"]
    with Repository(tmp_path / "real.db") as repo:
        counts = import_user_csv_bundle(repo, USER_BUNDLE)
        assert counts["dolls"] == 61
        assert counts["remoldings"] == 987
        opt = EquipmentOptimizer(repo)
        rec = opt.recommendation
        for targets in (None, {k: rec.get_target_profile(k) for k in keys}):
            result = opt.allocate_remoldings(keys,targets_by_character=targets,character_level_override=60)
            assert result["missing_slots"] == 0
            assert result["solver"].get("rules_complete", True) is True
            assert all(row["phenomenon_status"]["desired"]["active"] for row in result["rows"])
            uids=[p["uid"] for row in result["rows"] for p in row["pieces"]]
            assert len(uids) == 30 == len(set(uids))
            # Verify each visible option derives from the selected physical
            # UID, rather than stale labels from a different recommendation.
            source = {p["uid"]: p for p in rec.owned_remolding_pieces()}
            for row in result["rows"]:
                summary = rec.equipped_piece_display(row["character_key"], row["pieces"])
                assert summary["assigned"] == 6
                for group in summary["groups"]:
                    for card in group["pieces"]:
                        if card["missing"]:
                            continue
                        actual = source[card["uid"]]
                        expected = sorted(
                            (str(slot.get("option_key") or ""),rec.slot_level_contribution(slot))
                            for slot in actual["slots"]
                        )
                        displayed = sorted((stat["option_key"],stat["level"]) for stat in card["stats"])
                        assert displayed == expected
        # The original screenshot was misread: it showed 탁류 강화, not
        # 탁류 강타. Both options in the actual piece contribute to Sentinel.
        owned = rec.owned_remolding_pieces()
        def count_both(other):
            return sum(1 for p in owned if all(
                any(slot.get("option_key") == k and rec.slot_level_contribution(slot) == 3
                    for slot in p["slots"])
                for k in ("sentinel_1", other)
            ))
        assert count_both("sentinel_7") == 6
        assert count_both("vanguard_7") == 0
        assert rec.options["sentinel_1"]["factorType"] == "sentinel"
        assert rec.options["sentinel_7"]["factorType"] == "sentinel"
        assert rec.options["vanguard_7"]["factorType"] == "vanguard"
