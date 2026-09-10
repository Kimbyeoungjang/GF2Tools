from __future__ import annotations

import json

import pytest

from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
from gfl2tool.services.formation_share import (
    FORMATION_SHARE_PREFIX,
    SKILL_CYCLE_SHARE_PREFIX,
    decode_formation_share,
    decode_skill_cycle_share,
    encode_formation_share,
    encode_skill_cycle_share,
    share_code_kind,
)
from gfl2tool.services.formations import FormationService


def _rows():
    return [
        {"position": 1, "doll_id": 1001, "name": "A", "actions": ["1", "2", ""]},
        {"position": 2, "doll_id": 1002, "name": "B", "actions": ["평", "스킬"]},
    ]


def test_skill_cycle_share_round_trip_contains_cycles_and_order_only():
    link = encode_skill_cycle_share(_rows())
    assert link.startswith(SKILL_CYCLE_SHARE_PREFIX)
    assert share_code_kind(link) == "skill-cycle"
    restored = decode_skill_cycle_share(link)
    assert [member.doll_id for member in restored.members] == [1001, 1002]
    assert list(restored.members[0].actions) == ["1", "2"]
    assert not hasattr(restored, "order")
    assert "remolding" not in link.lower()


def test_formation_share_round_trip_keeps_slots_cycles_and_order_but_no_build_data():
    rows = _rows()
    rows[0]["remolding_uids"] = ["private-piece"]
    rows[0]["remolding_targets"] = {"attack": {"level": 6}}
    rows[0]["rank"] = 6
    link = encode_formation_share("산성 제대", rows, [1002, 1001])
    assert link.startswith(FORMATION_SHARE_PREFIX)
    assert share_code_kind(link) == "formation"
    restored = decode_formation_share(link)
    assert restored.name == "산성 제대"
    assert [(member.position, member.doll_id) for member in restored.members] == [(1, 1001), (2, 1002)]
    assert list(restored.members[1].actions) == ["평", "스킬"]
    assert list(restored.order) == [1002, 1001]
    assert not hasattr(restored.members[0], "remolding_uids")
    assert not hasattr(restored.members[0], "rank")


def test_share_decoder_rejects_trailing_and_truncated_streams():
    link = encode_skill_cycle_share(_rows())
    with pytest.raises(ValueError):
        decode_skill_cycle_share(link + "AAAA")
    with pytest.raises(ValueError):
        decode_skill_cycle_share(link[:-3])


def test_formation_share_requires_owned_dolls_and_is_atomic(tmp_path):
    with Repository(tmp_path / "share.db") as repo:
        repo.replace_dolls([Doll(1001, "A", 60, 1)])
        svc = FormationService(repo)
        with pytest.raises(ValueError, match="없는 인형"):
            svc.create_shared("공유", [
                {"position": 1, "doll_id": 1001, "name": "A"},
                {"position": 2, "doll_id": 1002, "name": "B"},
            ])
        assert svc.list() == []


def test_formation_share_import_service_creates_unique_buildless_plan(tmp_path):
    with Repository(tmp_path / "share.db") as repo:
        repo.replace_dolls([Doll(1001, "A", 60, 1), Doll(1002, "B", 60, 1)])
        svc = FormationService(repo)
        svc.create("산성 제대 (공유)")
        plan_id = svc.create_shared("산성 제대", [
            {"position": 1, "doll_id": 1001, "name": "A"},
            {"position": 2, "doll_id": 1002, "name": "B"},
        ])
        plan = svc.get(plan_id)
        assert plan["name"] == "산성 제대 (공유 2)"
        assert [member["position"] for member in plan["members"]] == [1, 2]
        assert all(member["remolding_uids"] == [] for member in plan["members"])
        assert all(member["remolding_targets"] == {} for member in plan["members"])


def test_bulk_formation_cycle_write_updates_and_clears_with_one_store_payload(tmp_path):
    store = FormationMemberPreferenceStore(tmp_path)
    store.set_plan_skill_actions(7, [
        {"position": 1, "doll_id": 1001, "actions": ["A", "B"]},
        {"position": 2, "doll_id": 1002, "actions": ["C"]},
    ])
    assert store.skill_actions(7, 1, 1001) == ["A", "B"]
    assert store.skill_actions(7, 2, 1002) == ["C"]
    store.set_plan_skill_actions(7, [
        {"position": 1, "doll_id": 1001, "actions": []},
    ])
    assert store.skill_actions(7, 1, 1001) == []
    assert store.skill_actions(7, 2, 1002) == ["C"]


def test_share_payload_is_compact_and_does_not_leak_unrelated_fields():
    link = encode_formation_share("x", [{
        "position": 1,
        "doll_id": 1001,
        "name": "A",
        "actions": ["평"],
        "remolding_uids": ["SECRET"],
        "remolding_targets": {"SECRET": 1},
        "level": 60,
        "rank": 6,
        "weapon": "SECRET",
    }], [1001])
    # Decode through the public API, then inspect the serialized semantic shape
    # by round-tripping to a plain dict. Only explicitly shared fields exist.
    shared = decode_formation_share(link)
    plain = {
        "name": shared.name,
        "members": [member.__dict__ for member in shared.members],
        "order": list(shared.order),
    }
    text = json.dumps(plain, ensure_ascii=False)
    assert "SECRET" not in text
    assert "remolding" not in text
    assert "weapon" not in text
    assert "rank" not in text
