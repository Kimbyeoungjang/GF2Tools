"""Fail closed before rewriting user JSON; never rename or delete damaged data."""
from __future__ import annotations

import json


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError('invalid JSON constant: ' + value)


def read_user_json(path, valid):
    """None means absent, not corrupt. Caller chooses a read-only fallback."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        if not path.is_symlink():
            return None
        raise ValueError(f'{path.name}: 설정 파일 링크가 손상되었습니다.') from None
    except OSError as exc:
        raise ValueError(f'{path.name}: 설정을 읽을 수 없어 저장을 차단했습니다.') from exc
    try:
        raw = json.loads(data.decode('utf-8'), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        if not isinstance(raw, dict) or not valid(raw):
            raise ValueError('invalid user document')
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError(f'{path.name}: 설정 파일이 손상되었거나 지원하지 않는 형식입니다. 원본을 보관하고 백업에서 복원하세요.') from exc
    return raw


def versioned_maps(raw, schema_id, versions, required, optional=()):
    return (raw.get('schema_id') == schema_id and type(raw.get('schema_version')) is int
            and raw['schema_version'] in versions
            and all(isinstance(raw.get(key), dict) for key in required)
            and all(key not in raw or isinstance(raw[key], dict) for key in optional))
