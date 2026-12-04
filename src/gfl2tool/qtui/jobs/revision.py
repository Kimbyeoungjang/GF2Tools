from __future__ import annotations

from collections.abc import Sequence

RevisionToken = tuple[int, int]


def _token(value: Sequence[int] | RevisionToken) -> RevisionToken:
    return int(value[0]), int(value[1])


def result_is_current(
    request_token: Sequence[int] | RevisionToken,
    worker_start: Sequence[int] | RevisionToken,
    worker_end: Sequence[int] | RevisionToken,
    current_request_connection_token: Sequence[int] | RevisionToken,
) -> bool:
    """Validate a worker result without comparing tokens across connections.

    ``PRAGMA data_version`` is meaningful only relative to the *same* SQLite
    connection and ``Connection.total_changes`` is explicitly connection-local.
    Therefore a worker token must never be compared to the GUI repository token.

    The worker start/end pair detects commits by other connections while the job
    was running.  Separately, the request token recorded on the GUI connection is
    compared with the current token from that *same* GUI connection, catching
    edits that happened while/after the calculation before the result is used.
    """
    return (
        _token(worker_start) == _token(worker_end)
        and _token(request_token) == _token(current_request_connection_token)
    )


def assignment_revision(repo):
    """GUI connection revision plus all file-backed optimization inputs."""
    from ...services.integrated_formation_revision import formation_file_token
    before = repo.state_token()
    files = formation_file_token(repo.path)
    if repo.state_token() != before:
        raise ValueError('계산 기준을 확인하는 동안 계정이 변경되었습니다.')
    return before, files


def assignment_revision_current(repo, expected):
    return assignment_revision(repo) == expected


def assignment_progress_counts(text):
    """Only bounded work units, not branch-and-bound node budgets, are percentable."""
    # A prefix such as '1/2 · ' identifies a stage, not its progress.
    label, _, tail = str(text).rpartition(' ')
    if not any(name in label for name in ('후보 평가', '후보 준비', '전수탐색', '현상 미달 복수 교체 탐색')):
        return None
    counts = tail.split('/')
    if len(counts) != 2 or not all(v.isascii() and v.isdecimal() and len(v) <= 18 for v in counts):
        return None
    done, total = map(int, counts)
    return (done, total) if total > 0 and 0 <= done <= total else None
