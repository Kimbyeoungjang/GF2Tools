"""Read-only catalog diagnostics; never mistake early release data for broken data."""
from __future__ import annotations

import math
from functools import lru_cache

import pytest

from gfl2tool import reference
from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from gfl2tool.services.data_quality import build_data_quality_snapshot, format_data_quality_snapshot
from gfl2tool.services.optimizer import _hungarian_max


def test_empty_repo_is_uncollected_not_zero(tmp_path):
    with Repository(tmp_path / "empty.db") as repo:
        data = build_data_quality_snapshot(repo)
    assert data["attachments"]["count"] is None
    assert data["equipment"]["weapons"] is None
    assert data["items"]["count"] is None
    assert "미수집" in format_data_quality_snapshot(data)


def test_report_flags_unmapped_effects_and_uncatalogued_owned_doll_without_guessing(tmp_path):
    type_row = next(row for row in reference.program_remolding_catalog()["mod_types"] if row.get("name_ko"))
    pid = int(type_row["id"]) * 10000 + 1
    with Repository(tmp_path / "sample.db") as repo:
        repo.replace_dolls([Doll(99999, "미등록", 1, 0)])
        data = build_data_quality_snapshot(
            repo,
            user_equipment={
                "attachments_by_uid": {
                    "1": {"part_id": pid, "effect_id": 41, "weapon_uid": 100},
                    "2": {"part_id": 999999999, "effect_id": 0, "weapon_uid": 0},
                },
                "weapons_by_uid": {},
                "items_by_id": {"300003": {"item_id": 300003, "quantity": 5}},
                "common_keys_by_uid": {},
            },
        )
    assert 99999 in data["dolls"]["owned_without_catalog"]
    assert data["attachments"]["unknown_effects"] == [(41, 1)]
    assert data["attachments"]["missing_weapon_links"] == 1
    assert data["attachments"]["unknown_types"] == [(99999, 1)]
    assert data["items"]["named_count"] == 1
    assert "ID 41" in format_data_quality_snapshot(data)


def test_pre_release_character_is_information_not_corruption(tmp_path, monkeypatch):
    catalog = dict(reference.program_dolls())
    catalog[1084] = {"id": 1084, "name_ko": "콜펜·도플갱어", "resource_name": "FutureColphneSSR", "duty_code": "Assist"}
    monkeypatch.setattr(reference, "program_dolls", lru_cache(maxsize=1)(lambda: catalog))
    with Repository(tmp_path / "future.db") as repo:
        data = build_data_quality_snapshot(repo)
    assert 1084 in data["dolls"]["provisional"]
    assert 1084 not in data["dolls"]["unresolved"]
    assert "선공개" in format_data_quality_snapshot(data)


def test_diagnostic_does_not_change_user_inventory(tmp_path):
    with Repository(tmp_path / "read-only.db") as repo:
        token_before = repo.state_token()
        assert build_data_quality_snapshot(repo)
        assert repo.state_token() == token_before


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "x", None])
def test_hungarian_rejects_nonfinite_scores(bad):
    with pytest.raises(ValueError, match="점수"):
        _hungarian_max([[0.5, bad], [0.5, 1]])


def test_hungarian_supports_cancel_and_unbalanced_inventory():
    with pytest.raises(InterruptedError):
        _hungarian_max([[0, 1]], should_cancel=lambda: True)
    assert _hungarian_max([[10.0], [9.0], [7.0]]) == [0, None, None]
    assert _hungarian_max([]) == []
