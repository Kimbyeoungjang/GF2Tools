from __future__ import annotations

from gfl2tool.models import Doll, FormationMember, GameFormation
from gfl2tool.repository import Repository
from gfl2tool.services.formations import FormationService


def test_formation_member_accepts_linked_nemesis_radiance(tmp_path):
    with Repository(tmp_path / "linked.db") as repo:
        repo.replace_dolls([Doll(1008, "네메시스", 60, 1)])
        service = FormationService(repo)
        plan_id = service.create("연동 보유")

        service.set_member(plan_id, 1, 1075)
        member = service.get(plan_id)["members"][0]

        assert member["doll_id"] == 1075
        assert member["doll_name"] == "네메시스·연광"
        # Linked ownership is resolved at read/validation time only. The imported
        # account table remains faithful to the original payload.
        assert repo.con.execute("SELECT 1 FROM dolls WHERE doll_id=1075").fetchone() is None


def test_shared_formation_accepts_linked_nemesis_radiance(tmp_path):
    with Repository(tmp_path / "linked-share.db") as repo:
        repo.replace_dolls([Doll(1008, "네메시스", 60, 1)])
        service = FormationService(repo)

        plan_id = service.create_shared(
            "공유 연광",
            [{"position": 1, "doll_id": 1075, "name": "네메시스·연광"}],
        )

        member = service.get(plan_id)["members"][0]
        assert member["doll_id"] == 1075
        assert member["doll_name"] == "네메시스·연광"


def test_game_formation_import_accepts_linked_nemesis_radiance(tmp_path):
    with Repository(tmp_path / "linked-game.db") as repo:
        repo.replace_dolls([Doll(1008, "네메시스", 60, 1)])
        repo.replace_game_formations(
            [GameFormation("게임 연광", [FormationMember(1075, "네메시스·연광")])]
        )
        service = FormationService(repo)

        game_id = service.list_game_formations()[0]["id"]
        plan_id = service.import_game_formation(game_id)

        member = service.get(plan_id)["members"][0]
        assert member["doll_id"] == 1075
        assert member["doll_name"] == "네메시스·연광"
