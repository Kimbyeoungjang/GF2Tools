from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ...repository import Repository
from ...services.optimizer import EquipmentOptimizer
from ...services.remolding_recommendation import RemoldingRecommendationService


def score_owned_remoldings(
    db_path: str,
    character_key: str,
    *,
    serial: int,
    state_token: tuple[int, int],
    snapshot: list[dict[str, Any]] | None,
    should_cancel: Callable[[], bool],
):
    """Score one character's owned pieces in a worker-owned repository."""
    with Repository(db_path) as repo:
        svc = RemoldingRecommendationService(repo)
        pieces = snapshot if snapshot is not None else svc.owned_remolding_pieces()
        rows = svc.score_remolding_pieces(character_key, pieces, should_cancel=should_cancel)
        return character_key, serial, state_token, pieces, rows, bool(should_cancel())


def best_remolding_set(
    db_path: str,
    character_key: str,
    request_token: tuple[int, int],
    character_level_override: int | None = None,
    should_cancel: Callable[[], bool] | None = None,
    on_progress: Callable[[dict], None] | None = None,
    exhaustive_limit: int | None = None,
    search_mode: str = "auto",
):
    with Repository(db_path) as repo:
        worker_start = repo.state_token()
        optimizer = EquipmentOptimizer(repo)
        result = optimizer.best_remolding_set(
            character_key,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            on_progress=on_progress,
            exhaustive_limit=exhaustive_limit,
            search_mode=search_mode,
        )
        result["character_level"] = optimizer.calculation_level_for_key(
            character_key, character_level_override
        )
        return request_token, worker_start, repo.state_token(), result


def allocate_owned_remoldings(
    db_path: str,
    character_keys: list[str],
    request_token: tuple[int, int],
    should_cancel: Callable[[], bool] | None = None,
    *,
    character_level_override: int | None = None,
    character_priority_order: list[str] | None = None,
    on_progress: Callable[[dict], None] | None = None,
    exhaustive_limit: int | None = None,
    search_mode: str = "auto",
):
    with Repository(db_path) as repo:
        worker_start = repo.state_token()
        optimizer = EquipmentOptimizer(repo)
        service = RemoldingRecommendationService(repo)
        targets = {key: service.get_target_profile(key) for key in character_keys}
        result = optimizer.allocate_remoldings(
            character_keys,
            targets_by_character=targets,
            priority_character_keys=set(),
            character_priority_order=character_priority_order,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            on_progress=on_progress,
            exhaustive_limit=exhaustive_limit,
            search_mode=search_mode,
        )
        return request_token, worker_start, repo.state_token(), result


def _isolated_remolding_job(db_path, operation, *args, **kwargs):
    # Spawned children do not inherit the application's reference override root.
    from pathlib import Path
    from ... import reference
    reference.configure_override_root(Path(db_path).parent)
    return operation(db_path, *args, **kwargs)


def run_remolding_job(operation, db_path, *args, search_mode='auto', **kwargs):
    if search_mode == 'fast':
        return operation(db_path, *args, search_mode=search_mode, **kwargs)
    from ...services.solver_process import run_isolated
    return run_isolated(_isolated_remolding_job, db_path, operation, *args,
                        search_mode=search_mode, **kwargs)


EXHAUSTIVE_UI_LIMIT = 1_000_000

def estimate_owned_remolding_allocations(db_path, character_keys, request_token, should_cancel=None):
    """Count only up to the UI's supported exhaustive budget, off the GUI thread."""
    with Repository(db_path) as repo:
        worker_start = repo.state_token()
        count = EquipmentOptimizer(repo).estimate_remolding_allocations(
            character_keys, cap=EXHAUSTIVE_UI_LIMIT, should_cancel=should_cancel)
        return request_token, worker_start, repo.state_token(), count


def remolding_progress_state(event):
    """Return a truthful per-stage progress label and a Qt-safe range."""
    detail = str(event.get('detail') or '리몰딩 계산 중')
    done, total = event.get('work_done'), event.get('work_total')
    if type(done) is int and type(total) is int and total > 0 and 0 <= done <= total:
        unit = str(event.get('work_unit') or '작업')
        label = f'{detail} · {done:,}/{total:,} {unit}'
        if total <= 2_147_483_647:
            return label, total, done
        return label, 1000, done * 1000 // total
    return detail, 0, 0


def read_allocation_archive(path):
    """Saved results are historical reports, never an equipment import."""
    import json
    from pathlib import Path
    source = Path(path)
    if source.stat().st_size > 64 * 1024 * 1024:
        raise ValueError('리몰딩 결과 파일이 너무 큽니다.')
    payload = json.loads(source.read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise ValueError('지원하지 않는 리몰딩 결과 형식입니다.')
    if payload.get('schema') == 'gf2-remolding-result-1':
        result = payload.get('result')
    elif 'schema' not in payload and 'rows' in payload and 'total_score' in payload:
        result = payload  # previous selected-allocation export
    else:
        raise ValueError('지원하지 않는 리몰딩 결과 형식입니다.')
    if not isinstance(result, dict) or not isinstance(result.get('rows'), list) or len(result['rows']) > 500:
        raise ValueError('잘못된 리몰딩 결과입니다.')
    import math
    def number(value):
        return type(value) in (int, float) and math.isfinite(value)
    if not number(result.get('total_score', 0)) or not isinstance(result.get('solver', {}), dict):
        raise ValueError('잘못된 리몰딩 결과 요약입니다.')
    for row in result['rows']:
        if (not isinstance(row, dict) or not isinstance(row.get('character'), dict)
                or not isinstance(row.get('pieces'), list) or len(row['pieces']) > 6
                or not number(row.get('score', 0)) or type(row.get('missing', 0)) is not int
                or row.get('missing', 0) < 0
                or any(not isinstance(piece, dict) for piece in row['pieces'])
                or not isinstance(row.get('target_status', []), list)
                or any(not isinstance(target, dict) for target in row.get('target_status', []))):
            raise ValueError('잘못된 인형별 리몰딩 결과입니다.')
    return result


def write_allocation_archive(path, result):
    from datetime import datetime, timezone
    from ...atomic_io import atomic_write_json
    from ..._version import __version__
    atomic_write_json(path, {'schema': 'gf2-remolding-result-1', 'program_version': __version__,
                             'saved_at': datetime.now(timezone.utc).isoformat(),
                             'result': result}, ensure_ascii=False, indent=2)
