"""A future Doll should work without inventing an exact remolding rule."""
from __future__ import annotations

from gfl2tool import reference
from gfl2tool.models import Doll
from gfl2tool.qtui.data import OwnedDollCatalog
from gfl2tool.repository import Repository
from gfl2tool.services.dolls import DollCharacterResolver
from gfl2tool.services.remolding_character_fallback import duty_from_catalog
from gfl2tool.services.remolding_recommendation import RemoldingRecommendationService


def _future_doll(monkeypatch, did=1200, *, name="신규 인형", duty="Suppress", **extra):
    catalog = dict(reference.program_dolls())
    catalog[did] = {"id": did, "name_ko": name, "resource_name": f"Future{did}SSR", "duty_code": duty, **extra}
    monkeypatch.setattr(reference, "program_dolls", lambda: catalog)


def test_future_character_uses_duty_without_fabricating_element_or_phenomenon(tmp_path, monkeypatch):
    _future_doll(monkeypatch)
    with Repository(tmp_path / "future.db") as repo:
        repo.replace_dolls([Doll(1200, "신규 인형", 60, 0)])
        character_key = DollCharacterResolver(repo).character_key_for_doll(1200)
        assert character_key == "doll_1200"
        service = RemoldingRecommendationService(repo)
        char = service.get_character(character_key)
        assert char["dollType"] == "sentinel"
        assert char["elementType"] == ""
        assert char["profileSource"] == "role_fallback"
        assert [(x["factorType"], x["count"]) for x in char["slotDistribution"]] == [
            ("sentinel", 4), ("vanguard", 2),
        ]
        assert service.phenomenon_requirements(character_key) == {}
        assert service.default_target_profile(character_key)
        assert service.recommendations(character_key)
        assert service.score_option(character_key, "sentinel_1")["eligible"] is True
        # Never recommend an elemental buff as if an unknown element were physical.
        elemental = next(key for key, opt in service.options.items() if opt.get("elementType"))
        score = service.score_option(character_key, elemental)
        assert score["eligible"] is False
        assert "속성 미확인" in score["ineligibleReason"]
        entry = {e["doll_id"]: e for e in OwnedDollCatalog(repo).entries()}[1200]
        assert entry["factor_type"] == "sentinel"
        assert entry["element_label"] == "속성 미확인"
        assert entry["character_key"] == character_key


def test_user_can_override_provisional_class_element_and_slots(tmp_path, monkeypatch):
    _future_doll(monkeypatch, did=1201, name="새 뱅가드", duty="Scout")
    with Repository(tmp_path / "future-edit.db") as repo:
        service = RemoldingRecommendationService(repo)
        assert service.has_character("doll_1201")
        assert service.get_character("doll_1201")["dollType"] == "vanguard"
        updated = service.save_character_profile(
            "doll_1201", slot_counts={"vanguard": 3, "sentinel": 2, "bulwark": 1},
            element_type="electric", tags=["광역형", "공격계수"],
        )
        assert updated["elementType"] == "electric"
        assert updated["profileSource"] == "user_configured"
        assert sum(s["count"] for s in updated["slotDistribution"]) == 6
        # A user-entered 3+2+1 distribution is not an authoritative stage table.
        assert service.phenomenon_requirements("doll_1201") == {}
        restored = RemoldingRecommendationService(repo).get_character("doll_1201")
        assert restored["elementType"] == "electric"
        assert {s["factorType"]: s["count"] for s in restored["slotDistribution"]} == {
            "vanguard": 3, "sentinel": 2, "bulwark": 1,
        }
        assert restored["tags"] == ["광역형", "공격계수"]


def test_unknown_duty_and_absent_catalog_are_editable_not_misclassified(tmp_path, monkeypatch):
    _future_doll(monkeypatch, did=1202, name="미분류", duty="Other")
    with Repository(tmp_path / "missing-duty.db") as repo:
        repo.replace_dolls([Doll(1202, "미분류", 41, 2), Doll(1300, "테이블 미등록", 23, 1)])
        service = RemoldingRecommendationService(repo)
        for did in (1202, 1300):
            char = service.get_character(f"doll_{did}")
            assert char["profileSource"] == "manual_required"
            assert char["dollType"] == ""
            assert char["slotDistribution"] == []
            assert service.phenomenon_requirements(f"doll_{did}") == {}
            assert DollCharacterResolver(repo).character_key_for_doll(did) == f"doll_{did}"
        saved = service.save_character_profile(
            "doll_1300", slot_counts={"support": 4, "bulwark": 2},
            doll_type="support", element_type="", tags=[],
        )
        assert saved["dollType"] == "support"
        assert saved["elementType"] == ""
        assert saved["profileSource"] == "user_configured"


def test_known_characters_are_not_shadowed_by_fallbacks(tmp_path):
    with Repository(tmp_path / "known.db") as repo:
        svc = RemoldingRecommendationService(repo)
        existing = reference.remolding_characters()
        assert set(existing).issubset(svc.base_characters)
        assert not [k for k in svc.base_characters if k.startswith("doll_")]
        resolver = DollCharacterResolver(repo, recommendation=svc)
        assert resolver.character_key_for_doll(1078) == "faelynn"
        assert resolver.character_key_for_doll(1079) == "koleda"
        assert svc.get_character("faelynn")["elementType"] == "corrosion"
        assert svc.phenomenon_requirements("koleda")["꽃"]["vanguard"] == 18


def test_duty_mapping_is_explicit_and_unknown_is_not_sentinel():
    for duty, factor in (("Suppress", "sentinel"), ("Scout", "vanguard"),
                         ("Guard", "bulwark"), ("Assist", "support")):
        assert duty_from_catalog({"duty_code": duty}) == factor
    assert duty_from_catalog({"duty_code": "Unknown"}) == ""
    assert duty_from_catalog({"duty_id": 4}) == "sentinel"


def test_unknown_element_is_not_defaulted_to_physical(tmp_path, monkeypatch):
    _future_doll(monkeypatch, did=1203, name="속성 불명", duty="Guard")
    with Repository(tmp_path / "unknown-element.db") as repo:
        svc = RemoldingRecommendationService(repo)
        char = svc.save_character_profile(
            "doll_1203", slot_counts={"bulwark": 4, "support": 2},
            element_type="", tags=[],
        )
        assert char["elementType"] == ""
        assert RemoldingRecommendationService(repo).get_character("doll_1203")["elementType"] == ""


def test_future_exact_rule_inherits_provisional_user_settings(tmp_path, monkeypatch):
    _future_doll(monkeypatch, did=1204, name="미래 인형", duty="Suppress")
    with Repository(tmp_path / "future-migrate.db") as repo:
        old = RemoldingRecommendationService(repo)
        old.save_character_profile(
            "doll_1204", slot_counts={"sentinel": 3, "vanguard": 2, "bulwark": 1},
            element_type="electric", tags=["단일형", "공격계수"],
        )
        old.set_override("doll_1204", "sentinel_1", score_adjustment=75)
        old.save_target_profiles({"doll_1204": {"sentinel_1": {"level": 5, "weight": 900, "priority": 1}}})
        now = dict(reference.remolding_characters())
        now["future1204"] = {
            "id": 64, "key": "future1204", "nameKR": "미래 인형",
            "dollType": "sentinel", "elementType": "corrosion",
            "slotTypes": ["sentinel", "vanguard", "bulwark"],
            "imagoformType": "imagoform_420", "tags": ["광역형", "공격계수"],
        }
        monkeypatch.setattr(reference, "remolding_characters", lambda: now)
        upgraded = RemoldingRecommendationService(repo)
        assert not upgraded.has_character("doll_1204")
        assert upgraded.has_character("future1204")
        assert DollCharacterResolver(repo, recommendation=upgraded).character_key_for_doll(1204) == "future1204"
        char = upgraded.get_character("future1204")
        assert char["elementType"] == "electric"
        assert {s["factorType"]: s["count"] for s in char["slotDistribution"]} == {
            "sentinel": 3, "vanguard": 2, "bulwark": 1,
        }
        assert upgraded.get_override("future1204", "sentinel_1")["score_adjustment"] == 75
        assert upgraded.get_target_profile("future1204")["sentinel_1"]["level"] == 5
        assert not repo.con.execute(
            "SELECT 1 FROM remolding_character_profiles WHERE character_key='doll_1204'"
        ).fetchone()


def test_explicit_doll_id_precedes_misleading_imported_alias(tmp_path):
    # These two playable variants may share a generic alias. Display names
    # must never override the character rule's explicit numerical ID.
    with Repository(tmp_path / "doll-identity.db") as repo:
        repo.replace_dolls([Doll(1075, "네메시스", 60, 6)])
        key = DollCharacterResolver(repo).character_key_for_doll(1075)
        assert key == "nemesis_gnosis"
