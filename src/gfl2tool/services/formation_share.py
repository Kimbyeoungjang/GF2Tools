from __future__ import annotations

import base64
import json
import zlib
from dataclasses import dataclass
from typing import Any, Iterable

SKILL_CYCLE_SHARE_PREFIX = "GFL2T://share/skill-cycle/1/"
FORMATION_SHARE_PREFIX = "GFL2T://share/formation/1/"
SCHEMA_VERSION = 1
MAX_SHARE_BYTES = 64_000
MAX_MEMBERS = 6
MAX_TURNS = 64
MAX_ACTION_LENGTH = 240
MAX_NAME_LENGTH = 100


def _clean_actions(value: object) -> list[str]:
    rows = value if isinstance(value, (list, tuple)) else []
    out = [str(item or "").strip()[:MAX_ACTION_LENGTH] for item in rows[:MAX_TURNS]]
    while out and not out[-1]:
        out.pop()
    return out


def _clean_doll_id(value: object) -> int:
    try:
        doll_id = int(value)
    except (TypeError, ValueError):
        return 0
    return doll_id if doll_id > 0 else 0


def _clean_position(value: object) -> int:
    try:
        position = int(value)
    except (TypeError, ValueError):
        return 0
    return position if 1 <= position <= MAX_MEMBERS else 0


def _clean_order(values: object, allowed: Iterable[int]) -> list[int]:
    allowed_order = [int(value) for value in allowed if int(value) > 0]
    allowed_set = set(allowed_order)
    raw_values = values if isinstance(values, (list, tuple)) else []
    out: list[int] = []
    seen: set[int] = set()
    for raw in raw_values:
        doll_id = _clean_doll_id(raw)
        if doll_id in allowed_set and doll_id not in seen:
            seen.add(doll_id)
            out.append(doll_id)
    out.extend(doll_id for doll_id in allowed_order if doll_id not in seen)
    return out


def _encode(prefix: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_SHARE_BYTES:
        raise ValueError("공유 데이터가 허용 크기를 초과합니다.")
    compressed = zlib.compress(raw, level=9)
    token = base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")
    return prefix + token


def _decode(code: str) -> tuple[str, dict[str, Any]]:
    text = str(code or "").strip()
    if text.startswith(SKILL_CYCLE_SHARE_PREFIX):
        kind = "skill-cycle"
        token = text[len(SKILL_CYCLE_SHARE_PREFIX):]
    elif text.startswith(FORMATION_SHARE_PREFIX):
        kind = "formation"
        token = text[len(FORMATION_SHARE_PREFIX):]
    else:
        raise ValueError("지원하지 않는 GF2Tools 공유 코드입니다.")
    if not token or len(token) > MAX_SHARE_BYTES * 2:
        raise ValueError("공유 코드 길이가 올바르지 않습니다.")
    token += "=" * (-len(token) % 4)
    try:
        compressed = base64.b64decode(token.encode("ascii"), altchars=b"-_", validate=True)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed, MAX_SHARE_BYTES + 1)
        remaining = MAX_SHARE_BYTES + 1 - len(raw)
        if remaining > 0:
            raw += decoder.flush(remaining)
    except (ValueError, zlib.error) as exc:
        raise ValueError("공유 코드를 해석하지 못했습니다.") from exc
    if len(raw) > MAX_SHARE_BYTES or decoder.unconsumed_tail:
        raise ValueError("공유 데이터가 허용 크기를 초과합니다.")
    if not decoder.eof or decoder.unused_data:
        raise ValueError("공유 데이터가 완전한 단일 압축 스트림이 아닙니다.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("공유 데이터의 JSON 형식이 올바르지 않습니다.") from exc
    if not isinstance(payload, dict):
        raise ValueError("공유 데이터 형식이 올바르지 않습니다.")
    if int(payload.get("v") or 0) != SCHEMA_VERSION or payload.get("kind") != kind:
        raise ValueError("현재 버전에서 지원하지 않는 공유 코드입니다.")
    return kind, payload


@dataclass(frozen=True)
class SharedSkillCycleMember:
    doll_id: int
    name: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class SharedSkillCycles:
    members: tuple[SharedSkillCycleMember, ...]


@dataclass(frozen=True)
class SharedFormationMember:
    position: int
    doll_id: int
    name: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class SharedFormation:
    name: str
    members: tuple[SharedFormationMember, ...]
    order: tuple[int, ...]


def encode_skill_cycle_share(members: Iterable[dict[str, Any]]) -> str:
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    available: list[int] = []
    for raw in list(members)[:MAX_MEMBERS]:
        doll_id = _clean_doll_id(raw.get("doll_id"))
        if doll_id <= 0 or doll_id in seen:
            continue
        seen.add(doll_id)
        available.append(doll_id)
        actions = _clean_actions(raw.get("actions"))
        rows.append({
            "d": doll_id,
            "n": str(raw.get("name") or "")[:MAX_NAME_LENGTH],
            "a": actions,
        })
    if not rows:
        raise ValueError("공유할 스킬 사이클 인형이 없습니다.")
    if not any(row["a"] for row in rows):
        raise ValueError("공유할 스킬 사이클이 없습니다.")
    payload = {
        "v": SCHEMA_VERSION,
        "kind": "skill-cycle",
        "members": rows,
    }
    return _encode(SKILL_CYCLE_SHARE_PREFIX, payload)


def decode_skill_cycle_share(code: str) -> SharedSkillCycles:
    kind, payload = _decode(code)
    if kind != "skill-cycle":
        raise ValueError("스킬 사이클 공유 코드가 아닙니다.")
    rows = payload.get("members")
    if not isinstance(rows, list):
        raise ValueError("스킬 사이클 공유 데이터가 올바르지 않습니다.")
    members: list[SharedSkillCycleMember] = []
    seen: set[int] = set()
    for raw in rows[:MAX_MEMBERS]:
        if not isinstance(raw, dict):
            continue
        doll_id = _clean_doll_id(raw.get("d"))
        if doll_id <= 0 or doll_id in seen:
            continue
        seen.add(doll_id)
        members.append(SharedSkillCycleMember(
            doll_id=doll_id,
            name=str(raw.get("n") or "")[:MAX_NAME_LENGTH],
            actions=tuple(_clean_actions(raw.get("a"))),
        ))
    if not members or not any(member.actions for member in members):
        raise ValueError("스킬 사이클 공유 데이터에 사용할 내용이 없습니다.")
    return SharedSkillCycles(members=tuple(members))


def encode_formation_share(
    plan_name: str,
    members: Iterable[dict[str, Any]],
    order: Iterable[object] | None = None,
) -> str:
    rows: list[dict[str, Any]] = []
    seen_dolls: set[int] = set()
    seen_positions: set[int] = set()
    available: list[int] = []
    for raw in list(members)[:MAX_MEMBERS]:
        position = _clean_position(raw.get("position"))
        doll_id = _clean_doll_id(raw.get("doll_id"))
        if position <= 0 or doll_id <= 0 or position in seen_positions or doll_id in seen_dolls:
            continue
        seen_positions.add(position)
        seen_dolls.add(doll_id)
        available.append(doll_id)
        rows.append({
            "p": position,
            "d": doll_id,
            "n": str(raw.get("name") or raw.get("doll_name") or "")[:MAX_NAME_LENGTH],
            "a": _clean_actions(raw.get("actions")),
        })
    if not rows:
        raise ValueError("공유할 제대 인형이 없습니다.")
    payload = {
        "v": SCHEMA_VERSION,
        "kind": "formation",
        "name": str(plan_name or "공유 제대").strip()[:MAX_NAME_LENGTH] or "공유 제대",
        "members": rows,
        "order": _clean_order(list(order or []), available),
    }
    return _encode(FORMATION_SHARE_PREFIX, payload)


def decode_formation_share(code: str) -> SharedFormation:
    kind, payload = _decode(code)
    if kind != "formation":
        raise ValueError("제대 공유 코드가 아닙니다.")
    rows = payload.get("members")
    if not isinstance(rows, list):
        raise ValueError("제대 공유 데이터가 올바르지 않습니다.")
    members: list[SharedFormationMember] = []
    seen_dolls: set[int] = set()
    seen_positions: set[int] = set()
    for raw in rows[:MAX_MEMBERS]:
        if not isinstance(raw, dict):
            continue
        position = _clean_position(raw.get("p"))
        doll_id = _clean_doll_id(raw.get("d"))
        if position <= 0 or doll_id <= 0 or position in seen_positions or doll_id in seen_dolls:
            continue
        seen_positions.add(position)
        seen_dolls.add(doll_id)
        members.append(SharedFormationMember(
            position=position,
            doll_id=doll_id,
            name=str(raw.get("n") or "")[:MAX_NAME_LENGTH],
            actions=tuple(_clean_actions(raw.get("a"))),
        ))
    if not members:
        raise ValueError("제대 공유 데이터에 편성 인형이 없습니다.")
    members.sort(key=lambda item: item.position)
    available = [member.doll_id for member in members]
    return SharedFormation(
        name=str(payload.get("name") or "공유 제대").strip()[:MAX_NAME_LENGTH] or "공유 제대",
        members=tuple(members),
        order=tuple(_clean_order(payload.get("order"), available)),
    )


def share_code_kind(code: str) -> str:
    kind, _payload = _decode(code)
    return kind
