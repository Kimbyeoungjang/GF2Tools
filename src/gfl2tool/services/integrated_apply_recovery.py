"""Crash recovery for SQLite commits with local JSON sidecars.

The external journal precedes the JSON replacement; the SQLite marker is
committed with the SQL changes. Recovery only replaces known old/new
bytes, never an independently edited sidecar.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

from ..atomic_io import atomic_text_writer, atomic_write_bytes

JOURNAL_NAME = '.gfl2_integrated_apply.json'
MARKER = 'integrated_apply_commit'
PREFERENCES_NAME = 'formation_member_preferences.json'
ACCOUNT_JOURNAL_NAME = '.gfl2_account_import.json'
ACCOUNT_MARKER = 'account_import_commit'
ACCOUNT_SIDECAR = 'master_data/tactic_equipment_user.json'


def journal_path(db_path):
    return Path(db_path).parent / JOURNAL_NAME


# A multiple of three keeps base64 padding confined to the last chunk.
_BASE64_CHUNK = 3 * 256 * 1024
_COMPARE_CHUNK = 1024 * 1024


def _write_snapshot(handle, raw):
    if raw is None:
        handle.write('null')
        return
    handle.write('{"bytes":"')
    view = memoryview(raw)
    digest = hashlib.sha256()
    for start in range(0, len(view), _BASE64_CHUNK):
        chunk = view[start:start + _BASE64_CHUNK]
        digest.update(chunk)
        handle.write(base64.b64encode(chunk).decode('ascii'))
    handle.write('","sha256":"' + digest.hexdigest() + '"}')


def _write_journal(path, metadata, previous, new):
    """Write schema 1 without materializing either full base64 string."""
    with atomic_text_writer(path) as handle:
        handle.write('{')
        for key, value in metadata.items():
            json.dump(key, handle, ensure_ascii=False)
            handle.write(':')
            json.dump(value, handle, ensure_ascii=False)
            handle.write(',')
        handle.write('"previous":')
        _write_snapshot(handle, previous)
        handle.write(',"new":')
        _write_snapshot(handle, new)
        handle.write('}')


def _matching_snapshots(path, *snapshots):
    """Compare a single file read against known byte strings, with bounded memory."""
    views = [None if raw is None else memoryview(raw) for raw in snapshots]
    try:
        handle = path.open('rb')
    except FileNotFoundError:
        return tuple(raw is None for raw in snapshots)
    with handle:
        matches = [view is not None for view in views]
        offset = 0
        while any(matches):
            chunk = handle.read(_COMPARE_CHUNK)
            if not chunk:
                return tuple(match and len(view) == offset
                             for match, view in zip(matches, views))
            end = offset + len(chunk)
            matches = [match and chunk == view[offset:end]
                       for match, view in zip(matches, views)]
            offset = end
        return tuple(matches)


def _file_matches(path, expected):
    return _matching_snapshots(path, expected)[0]


def _unpack(value):
    if value is None:
        return None
    raw = base64.b64decode(value['bytes'], validate=True)
    if hashlib.sha256(raw).hexdigest() != value['sha256']:
        raise ValueError('복구 자료 해시 불일치')
    return raw


def prepare(repo, previous, new):
    """Called inside the same BEGIN IMMEDIATE as the plan changes."""
    return _prepare(repo, previous, new, JOURNAL_NAME, MARKER)


def _prepare(repo, previous, new, journal_name, marker_key):
    if not repo.con.in_transaction:
        raise RuntimeError('저장 트랜잭션이 없습니다.')
    path = repo.path.parent / journal_name
    if path.exists():
        raise RuntimeError('이전 저장 복구가 필요합니다.')
    marker = uuid.uuid4().hex
    _write_journal(path, {'schema': 1, 'database': repo.path.name,
                          'previous_marker': repo.get_meta(marker_key), 'marker': marker},
                   previous, new)
    repo.set_meta(marker_key, marker)
    return path


def recover(repo):
    """Finish recovery under a write reservation. Preserve any conflicting data."""
    return _recover(repo, JOURNAL_NAME, MARKER, PREFERENCES_NAME)


def _recover(repo, journal_name, marker_key, relative_target):
    path = repo.path.parent / journal_name
    if not path.exists():
        return False
    if repo.con.in_transaction:
        raise RuntimeError('저장 복구는 독립 작업이어야 합니다.')
    repo.con.execute('BEGIN IMMEDIATE')
    try:
        # A concurrent opener may have completed recovery while we waited.
        if not path.exists():
            return False
        try:
            record = json.loads(path.read_bytes())
            if record['schema'] != 1 or record['database'] != repo.path.name:
                raise ValueError('복구 대상 불일치')
            marker, previous_marker = record['marker'], record['previous_marker']
            if not isinstance(marker, str) or uuid.UUID(hex=marker).hex != marker or marker == previous_marker:
                raise ValueError('복구 식별자 오류')
            previous, new = _unpack(record['previous']), _unpack(record['new'])
            if new is None:
                raise ValueError('복구 자료 누락')
            committed = repo.get_meta(marker_key)
            if committed == marker:
                target = new
            elif committed == previous_marker:
                target = previous
            else:
                raise ValueError('DB 복구 상태 불일치')
            prefs = repo.path.parent / relative_target
            matches_previous, matches_new = _matching_snapshots(prefs, previous, new)
            if not (matches_previous or matches_new):
                raise ValueError('복구 대상 파일이 별도로 변경되었습니다.')
            if not (matches_new if committed == marker else matches_previous):
                if target is None:
                    prefs.unlink(missing_ok=True)
                else:
                    atomic_write_bytes(prefs, target)
            path.unlink()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError('저장 복구 실패. 복구 자료를 보존했습니다.') from exc
        return True
    finally:
        repo.con.rollback()  # recovery changes no SQL rows


def recover_account(repo):
    """Resolve an interrupted account CSV import without overwriting unrelated edits."""
    return _recover(repo, ACCOUNT_JOURNAL_NAME, ACCOUNT_MARKER, ACCOUNT_SIDECAR)


def prepare_account(repo, previous, new):
    return _prepare(repo, previous, new, ACCOUNT_JOURNAL_NAME, ACCOUNT_MARKER)


@contextmanager
def account_import_transaction(repo, payload, writer):
    """Commit the account rows and optional equipment sidecar as one recoverable unit."""
    if repo.con.in_transaction:
        raise ValueError('계정 가져오기는 독립 작업으로 실행해야 합니다.')
    recover_account(repo)
    repo.con.execute('BEGIN IMMEDIATE')
    target = repo.path.parent / ACCOUNT_SIDECAR
    try:
        previous = target.read_bytes() if payload is not None and target.exists() else None
        yield
        if payload is not None:
            # Match atomic_write_json's native text-mode newline translation.
            new = json.dumps(payload, ensure_ascii=False, indent=2).replace('\n', os.linesep).encode('utf-8')
            prepare_account(repo, previous, new)
            if not _file_matches(target, previous):
                raise ValueError('장비 데이터가 별도로 변경되었습니다.')
            writer(target, payload, ensure_ascii=False, indent=2)
            if not _file_matches(target, new):
                raise RuntimeError('장비 데이터 저장 결과가 일치하지 않습니다.')
        repo.con.commit()
    except BaseException:
        repo.con.rollback()
        recover_account(repo)
        raise
    recover_account(repo)
