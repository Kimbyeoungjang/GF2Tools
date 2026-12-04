from __future__ import annotations

from gfl2tool.models import Doll
from gfl2tool.qtui.data import OwnedDollCatalog
from gfl2tool.repository import Repository
from gfl2tool.services.dolls import DollCharacterResolver, expand_linked_owned_doll_rows


def test_linked_nemesis_forms_are_both_exposed_from_either_owned_id(tmp_path):
    for owned_id, owned_name in ((1008, "네메시스"), (1075, "네메시스·연광")):
        with Repository(tmp_path / f"nemesis-{owned_id}.db") as repo:
            repo.replace_dolls([Doll(owned_id, owned_name, 60, 6)])
            entries = {int(row["doll_id"]): row for row in OwnedDollCatalog(repo).entries()}

            assert {1008, 1075}.issubset(entries)
            assert entries[1008]["name"] == "네메시스"
            assert entries[1075]["name"] == "네메시스·연광"
            assert entries[1008]["character_key"] == "nemesis"
            assert entries[1075]["character_key"] == "nemesis_gnosis"
            assert entries[1008]["element_type"] == "corrosion"
            assert entries[1075]["element_type"] == "corrosion"

            mirrored_id = 1075 if owned_id == 1008 else 1008
            assert entries[mirrored_id]["linked_ownership"] is True
            assert entries[mirrored_id]["ownership_source_doll_id"] == owned_id
            # Storage remains faithful to the imported account payload.
            assert [int(row["doll_id"]) for row in repo.rows("dolls", order_by="doll_id")] == [owned_id]


def test_linked_ownership_expansion_does_not_duplicate_when_both_are_present():
    rows = [
        {"doll_id": 1008, "name": "네메시스", "level": 60, "rank": 6},
        {"doll_id": 1075, "name": "네메시스·연광", "level": 60, "rank": 6},
    ]
    expanded = expand_linked_owned_doll_rows(rows)
    assert sorted(int(row["doll_id"]) for row in expanded) == [1008, 1075]


def test_api_names_and_resource_names_resolve_remolding_identity(tmp_path):
    with Repository(tmp_path / "resolver.db") as repo:
        repo.replace_dolls([
            Doll(1025, "토로로", 60, 6),
            Doll(1045, "비욜카", 60, 6),
            Doll(1075, "네메시스·연광", 60, 6),
        ])
        resolver = DollCharacterResolver(repo)
        assert resolver.character_key_for_doll(1025) == "tololo"
        assert resolver.character_key_for_doll(1045) == "belka"
        assert resolver.character_key_for_doll(1075) == "nemesis_gnosis"


def test_owned_catalog_uses_resolved_element_for_tololo_and_biyoca(tmp_path):
    with Repository(tmp_path / "elements.db") as repo:
        repo.replace_dolls([
            Doll(1025, "토로로", 60, 6),
            Doll(1045, "비욜카", 60, 6),
        ])
        entries = {int(row["doll_id"]): row for row in OwnedDollCatalog(repo).entries()}
        assert entries[1025]["factor_type"] == "sentinel"
        assert entries[1025]["element_type"] == "hydro"
        assert entries[1025]["element_label"] != "속성 미확인"
        assert entries[1045]["factor_type"] == "vanguard"
        assert entries[1045]["element_type"] == "electric"
        assert entries[1045]["element_label"] != "속성 미확인"


def test_new_doll_remolding_identity_and_exact_flower_requirements(tmp_path):
    from gfl2tool import reference
    from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService

    reference.configure_override_root(None)
    with Repository(tmp_path / "new-dolls.db") as repo:
        repo.replace_dolls([
            Doll(1078, "페일린", 60, 0),
            Doll(1079, "콜레다", 60, 6),
        ])
        entries = {entry["doll_id"]: entry for entry in OwnedDollCatalog(repo).entries()}
        service = RemoldingRecommendationService(repo)
        for did, key, element, factor, slots, req in (
            (1078, "faelynn", "corrosion", "sentinel",
             {"sentinel": 4, "vanguard": 2, "bulwark": 0},
             {"bulwark": 3, "vanguard": 8, "sentinel": 18}),
            (1079, "koleda", "hydro", "vanguard",
             {"vanguard": 4, "sentinel": 2, "bulwark": 0},
             {"bulwark": 3, "vanguard": 18, "sentinel": 8}),
        ):
            assert entries[did]["character_key"] == key
            assert entries[did]["element_type"] == element
            assert entries[did]["factor_type"] == factor
            assert service.has_character(key)
            character = service.get_character(key)
            assert {x["factorType"]: x["count"] for x in character["slotDistribution"]} == slots
            assert service.phenomenon_requirements(key)["꽃"] == req
            assert service.default_target_profile(key)
            assert service.score_option(key, "sentinel_1")


def test_old_user_rules_override_retains_new_bundled_dolls(tmp_path):
    import json
    from gfl2tool import reference
    from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService

    original = reference.remolding_rules()
    old_rules = json.loads(json.dumps(original, ensure_ascii=False))
    old_rules["characters"] = [
        row for row in old_rules["characters"]
        if row["key"] not in ("faelynn", "koleda")
    ]
    old_rules["characters"][0]["tags"] = ["사용자설정"]
    root = tmp_path / "data" / "reference_data"
    root.mkdir(parents=True)
    (root / "remolding_rules.json").write_text(
        json.dumps(old_rules, ensure_ascii=False), encoding="utf-8"
    )
    reference.configure_override_root(tmp_path / "data")
    try:
        chars = reference.remolding_characters()
        assert chars["nemesis"]["tags"] == ["사용자설정"]
        assert chars["faelynn"]["elementType"] == "corrosion"
        assert chars["koleda"]["elementType"] == "hydro"
        assert RemoldingRecommendationService().get_character("koleda")["imagoform"]
    finally:
        reference.configure_override_root(None)
