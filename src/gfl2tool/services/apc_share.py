"""Conservative, read-only decoder of GFL2 APC share strings.

Only the version-1 layout observed in supplied APC examples is accepted.  The
character identifier and action mapping are *inferences*, not a game protocol
specification.  Unknown words are preserved and never converted to actions.

This module is intentionally pure: no game/network access, no file writes.
"""
from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Sequence

MAX_CODE_CHARS = 4096
MAX_ACTIONS = 512
# Confirmed against the supplied APC samples; do not guess for other words.
KNOWN_ACTION_WORDS = {3110: 0, 4110: 1, 5110: 2, 2110: 3}
# All *observed* special words have a thousands digit that matches a known
# skill family, but the meaning of their lower digits is not verified.  This
# mapping is a hypothesis for display only; it never feeds ``skills``.
FAMILY_SKILLS = {2: 3, 3: 0, 4: 1, 5: 2}
OBSERVED_SPECIAL_WORDS = frozenset({2220, 4210, 4220})


@dataclass(frozen=True, slots=True)
class APCShare:
    original: str
    raw: bytes
    version: int
    character_key: int
    doll_id_candidate: int
    character_variant: int
    metadata_word: int
    marker: int
    actions_raw: tuple[int, ...]
    skills: tuple[int | None, ...]

    @property
    def unknown_words(self) -> tuple[int, ...]:
        return tuple(sorted({word for word, skill in zip(self.actions_raw, self.skills) if skill is None}))

    @property
    def sequence_label(self) -> str:
        return "-".join(str(skill) if skill is not None else "?" for skill in self.skills)

    @property
    def special_action_candidates(self) -> tuple[tuple[int, int, int, int], ...]:
        """(1-based index, raw word, possible skill, remainder), not confirmed actions."""
        return tuple(
            (i, word, FAMILY_SKILLS[word // 1000], word % 1000)
            for i, word in enumerate(self.actions_raw, 1)
            if word in OBSERVED_SPECIAL_WORDS
        )

    @property
    def canonical_code(self) -> str:
        return "APC:" + base64.b64encode(self.raw).decode("ascii")

    @property
    def header_hex(self) -> str:
        return self.raw[:6].hex(" ").upper()


def decode_apc(text: str) -> APCShare:
    """Decode APC without interpreting unverified action codes or metadata."""
    if not isinstance(text, str):
        raise ValueError("APC 공유 코드는 문자열이어야 합니다.")
    code = text.strip()
    if code[:4].upper() == "APC:":
        code = code[4:]
    if not code or len(code) > MAX_CODE_CHARS:
        raise ValueError("APC 공유 코드 길이가 올바르지 않습니다.")
    # Reject embedded whitespace and non-ASCII rather than silently rewriting a
    # pasted code.  Strict Base64 validation catches unknown characters.
    if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", code) or len(code) % 4 == 1:
        raise ValueError("올바른 Base64 APC 코드가 아닙니다.")
    try:
        raw = base64.b64decode(code + "=" * (-len(code) % 4), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("APC 코드를 디코딩할 수 없습니다.") from exc
    if len(raw) < 9 or len(raw) % 2 != 1:
        raise ValueError("지원하지 않는 APC 데이터 길이입니다.")
    if raw[0] != 1 or raw[5] != 0x21 or raw[-1] != 0:
        raise ValueError("지원하지 않는 APC 형식입니다. 데이터를 변경하지 않았습니다.")
    count = (len(raw) - 7) // 2
    if not (1 <= count <= MAX_ACTIONS):
        raise ValueError("지원하지 않는 APC 스킬 항목 수입니다.")
    words = tuple(int.from_bytes(raw[i:i + 2], "little") for i in range(6, len(raw) - 1, 2))
    key = int.from_bytes(raw[1:3], "little")
    return APCShare(
        original=text,
        raw=raw,
        version=raw[0],
        character_key=key,
        doll_id_candidate=key // 10,
        character_variant=key % 10,
        metadata_word=int.from_bytes(raw[3:5], "little"),
        marker=raw[5],
        actions_raw=words,
        skills=tuple(KNOWN_ACTION_WORDS.get(word) for word in words),
    )


@dataclass(frozen=True, slots=True)
class APCCycleComparison:
    state: str
    checked: int
    matched: int
    mismatched: tuple[int, ...]
    unknown_local: tuple[int, ...]
    unknown_apc: tuple[int, ...]
    length_apc: int
    length_local: int


def compare_apc_cycle(share: APCShare, local_actions: Sequence[str], *, expected_doll_id: int | None = None) -> APCCycleComparison:
    """Compare only *explicit numeric* local actions. Never edit local data.

    Arbitrary free-form T1..Tn text may not mean a numbered game action.
    It is deliberately not interpreted as a match/mismatch.
    """
    if expected_doll_id is not None and share.doll_id_candidate != int(expected_doll_id):
        return APCCycleComparison("different_doll", 0, 0, (), (), (), len(share.skills), len(local_actions))
    if not local_actions or all(not str(value).strip() for value in local_actions):
        return APCCycleComparison("no_local_cycle", 0, 0, (), (), (), len(share.skills), len(local_actions))
    mismatched: list[int] = []
    unknown_local: list[int] = []
    unknown_apc: list[int] = []
    checked = matched = 0
    for idx in range(min(len(local_actions), len(share.skills))):
        value = str(local_actions[idx]).strip()
        if not re.fullmatch(r"[0-3]", value):
            unknown_local.append(idx + 1)
            continue
        skill = share.skills[idx]
        if skill is None:
            unknown_apc.append(idx + 1)
            continue
        checked += 1
        if skill == int(value):
            matched += 1
        else:
            mismatched.append(idx + 1)
    state = "different_length" if len(local_actions) != len(share.skills) else (
        "mismatch" if mismatched else (
            "partial" if unknown_apc or unknown_local else "match"
        )
    )
    return APCCycleComparison(
        state, checked, matched, tuple(mismatched), tuple(unknown_local), tuple(unknown_apc),
        len(share.skills), len(local_actions),
    )


@dataclass(frozen=True, slots=True)
class APCActionEdit:
    """An aligned, *descriptive* difference; not a game operation."""
    kind: str
    before_start: int  # one-based inclusive for nonempty segments
    before_end: int    # one-based inclusive; start > end for insertion
    after_start: int
    after_end: int
    before_raw: tuple[int, ...]
    after_raw: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class APCShareDelta:
    same_doll_id: bool
    same_character_variant: bool
    changed_header_fields: tuple[str, ...]
    action_changes: tuple[APCActionEdit, ...]
    length_before: int
    length_after: int
    common_prefix: int
    common_suffix: int
    state: str


def compare_apc_shares(before: APCShare, after: APCShare) -> APCShareDelta:
    """Compare two valid shares without changing, encoding or importing them.

    The aligned action edits are non-unique for cyclic sequences: they indicate
    what changed in two binary arrays, not what the player clicked.
    """
    fields = (
        ("version", before.version, after.version),
        ("character_key", before.character_key, after.character_key),
        ("metadata_word", before.metadata_word, after.metadata_word),
        ("marker", before.marker, after.marker),
    )
    changed = tuple(name for name, b, a in fields if b != a)
    old, new = before.actions_raw, after.actions_raw
    prefix = 0
    while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    while (suffix < min(len(old), len(new)) - prefix
           and old[-1-suffix] == new[-1-suffix]):
        suffix += 1
    edits = tuple(
        APCActionEdit(kind, i+1, j, k+1, l, old[i:j], new[k:l])
        for kind,i,j,k,l in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
        if kind != "equal"
    )
    same_doll = before.doll_id_candidate == after.doll_id_candidate
    same_variant = before.character_variant == after.character_variant
    if not same_doll:
        state = "different_doll"
    elif not changed and not edits:
        state = "identical"
    elif changed and not edits:
        state = "header_only"
    elif edits and not changed:
        state = "actions_only"
    else:
        state = "header_and_actions"
    return APCShareDelta(
        same_doll, same_variant, changed, edits,
        len(old), len(new), prefix, suffix, state,
    )
