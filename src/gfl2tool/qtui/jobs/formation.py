from __future__ import annotations

from ...repository import Repository
from ...services.optimizer import EquipmentOptimizer
from ...services.integrated_formation_revision import formation_file_token


def optimize_formation(
    db_path: str,
    plan_id: int,
    categories: set[str],
    request_token: tuple[int, int],
    should_cancel=None,
    *,
    character_level_override: int | None = None,
    character_priority_order: list[str] | None = None,
    on_progress=None,
):
    with Repository(db_path) as repo:
        worker_start = repo.state_token()
        files_start = formation_file_token(db_path)
        result = EquipmentOptimizer(repo).optimize_formation(
            plan_id,
            categories,
            remolding_character_priority_order=character_priority_order,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            on_progress=on_progress,
        )
        return request_token, worker_start, repo.state_token(), files_start, formation_file_token(db_path), result
