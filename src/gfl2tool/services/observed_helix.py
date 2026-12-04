"""Conservative interpretation of observed account helix/key fields.

The 0x2000 flag is supported by a two-shape, 60-doll crosswalk plus
screenshots of three dolls. It is NOT evidence for 13 individual node
indices, a generic unlock count, or passive key-bonus application.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from gf2_account_import.skill_parameters import projection

EXTRA_NODE_FLAG = 0x2000
OBSERVED_BASE_SHAPE = 0x1FFF
OBSERVED_EXTRA_SHAPE = 0x3FFF
KNOWN_SHAPES = frozenset((OBSERVED_BASE_SHAPE, OBSERVED_EXTRA_SHAPE))

# Verified against the 2026-11-21 in-game instruction screens of
# Sharkry (1022, 770/2) and Springfield (1047, 771/3).
# Submode is included to avoid asserting behavior for unobserved pairings.
OBSERVED_SKILL_STRATEGIES = {
    (770, 2): '우선순위 전략',
    (771, 3): '시간 순서 전략',
}
# Player-described UI choices confirmed against before/after CSV, but not
# accompanied by move-selection screenshots: do not label screen-verified.
USER_REPORTED_SKILL_STRATEGIES = {
    (257, 2): '기본 전략',
    (514, 2): '우선순위 전략',
    (771, 3): '시간 순서 전략',
    (259, 3): '시간 순서 전략',  # Hafsi 2026-11-22 subsequent capture
}
# Exact observed pair, *not* a blanket rule for all raw values. The recorded
# submode (2) on Hafsi is independent of the low byte (1) of mode_raw.
OBSERVED_MOVEMENT_EXCEPTIONS = {(257, 2): '밸런스형', (514, 2): '방어형'}
SKILL_CONDITION_LIMIT_OBSERVED = 30



def decode_helix_state(
    helix_values_raw: Any,
    expansion_key_ids_raw: Any,
    expansion_stage_raw: Any = None,
) -> dict[str, Any]:
    """Preserve 'missing' versus captured-but-not-equipped as distinct states.

    The unlock flag is a high-confidence inference for *observed shapes*;
    this function intentionally does not derive any stat contribution.
    """
    raw = None
    if (
        isinstance(helix_values_raw, list)
        and len(helix_values_raw) == 1
        and type(helix_values_raw[0]) is int
        and helix_values_raw[0] >= 0
    ):
        raw = helix_values_raw[0]
    verified_shape = raw in KNOWN_SHAPES
    # An unobserved shape may carry the bit but is not independently decoded.
    node3_unlocked_inferred = bool(raw & EXTRA_NODE_FLAG) if verified_shape else None
    if expansion_key_ids_raw is None:
        equipment_status = 'missing'
        equipped_ids: list[int] = []
    elif isinstance(expansion_key_ids_raw, list) and all(
        type(v) is int and v >= 0 for v in expansion_key_ids_raw
    ):
        equipped_ids = [v for v in expansion_key_ids_raw if v > 0]
        equipment_status = 'equipped' if equipped_ids else 'empty'
    else:
        equipped_ids = []
        equipment_status = 'invalid'
    return {
        'raw': raw,
        'raw_present': helix_values_raw is not None,
        'shape_known': verified_shape,
        'extra_node_flag_set': bool(raw & EXTRA_NODE_FLAG) if raw is not None else None,
        'node3_unlocked_inferred': node3_unlocked_inferred,
        'equipment_status': equipment_status,
        'equipped_expansion_keys': equipped_ids,
        'expansion_stage_raw': expansion_stage_raw if type(expansion_stage_raw) is int else None,
        'stats_auto_applied': False,
    }


def format_observed_helix(state: dict[str, Any]) -> tuple[str, str]:
    """Return short, explicit GUI labels for helix and equipped expansion key."""
    raw = state['raw']
    if raw is None:
        helix = '미수집' if not state['raw_present'] else '원시 배열 · 해석 미확정'
    elif state['shape_known']:
        helix = f"0x{raw:X} · #03 {'활성' if state['node3_unlocked_inferred'] else '미활성'} 추정"
    else:
        flag = '있음' if state['extra_node_flag_set'] else '없음'
        helix = f'0x{raw:X} · 0x2000 비트 {flag} (미검증 형식)'
    if state['expansion_stage_raw'] is not None:
        helix += f" · 별도 단계 원시 {state['expansion_stage_raw']}"
    equipment_status = state['equipment_status']
    if equipment_status == 'equipped':
        equipped = ', '.join(str(v) for v in state['equipped_expansion_keys'])
        key = f'장착 ID {equipped}'
    elif equipment_status == 'empty':
        key = '미장착 (수집됨)'
    elif equipment_status == 'missing':
        key = '장착 필드 없음 (미판정)' if state['raw_present'] else '미수집'
    else:
        key = '장착값 해석 불가'
    return helix, key


def analyze_skill_observation(skill_setting_raw: Any, ai_reference: Any = None) -> dict[str, Any] | None:
    """Summarize observed sequence structure, not in-game AI/skill behavior."""
    if not isinstance(skill_setting_raw, dict):
        return None
    rows = skill_setting_raw.get('entries')
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return None
    seq = [(row.get('skill_id'), row.get('parameter_raw')) for row in rows]
    try:
        counts = Counter(seq)
    except TypeError:
        return None
    mode = skill_setting_raw.get('mode_raw')
    submode = skill_setting_raw.get('submode_raw')
    # The composite mode is consistent with movement<<8 | strategy, but
    # submode_raw does NOT always match the low byte (Hafsi 257/2).
    # Keep the historical correlation flag for diagnostics, never as a rule
    # for all observed settings. Accept only explicitly verified exceptions.
    linked = (type(mode) is int and type(submode) is int and 0 <= mode
              and 0 <= submode <= 255 and (mode & 0xff) == submode)
    verified_exception = (mode, submode) in OBSERVED_MOVEMENT_EXCEPTIONS
    decode_allowed = linked or verified_exception
    movement_id = (mode >> 8) if decode_allowed else None
    movement = None
    movement_static_verified = False
    if decode_allowed and isinstance(ai_reference, dict):
        entries = ai_reference.get('ai_movements', [])
        if isinstance(entries, list):
            movement_labels = {r.get('id'): r.get('name_ko') for r in entries
                               if isinstance(r, dict) and type(r.get('id')) is int
                               and isinstance(r.get('name_ko'), str)}
            if movement_id in movement_labels:
                movement = movement_labels[movement_id]
                movement_static_verified = True
    # R6-compatible fallback only for two photographed combinations.
    if movement is None and verified_exception:
        movement = OBSERVED_MOVEMENT_EXCEPTIONS[(mode, submode)]
    if movement is None and (mode, submode) == (259, 3):
        movement = '밸런스형'
    if movement is None and (mode, submode) in ((770, 2), (771, 3)):
        movement = '공격형' 
    pair = (mode, submode) if type(mode) is int and type(submode) is int else None
    strategy = OBSERVED_SKILL_STRATEGIES.get(pair) or USER_REPORTED_SKILL_STRATEGIES.get(pair)
    screenshot_verified = pair in OBSERVED_SKILL_STRATEGIES
    static_verified = False
    # New R7 static definitions are keyed by the actual strategy id (submode),
    # but apply only when the captured pair has the verified 768 offset.
    if decode_allowed and isinstance(ai_reference, dict):
        catalog = ai_reference.get('ai_strategies', [])
        if isinstance(catalog, list):
            names = {r.get('id'):r.get('name_ko') for r in catalog
                     if isinstance(r, dict) and type(r.get('id')) is int
                     and isinstance(r.get('name_ko'), str)}
            strategy_id = mode & 0xff
            if strategy_id in names and names[strategy_id]:
                strategy = names[strategy_id]
                static_verified = True
    # A strict period has at least two complete matching cycles; a merely
    # repeated entry or matching first/last row is not sufficient.
    strict_period = next(
        (p for p in range(1, len(seq) // 2 + 1)
         if all(seq[i] == seq[i % p] for i in range(len(seq)))),
        None,
    )
    return {
        'mode_raw': mode,
        'submode_raw': submode,
        'mode_submode_link': linked,
        'observed_mode_submode_exception': verified_exception,
        'movement_id': movement_id,
        'movement_label': movement,
        'movement_static_verified': movement_static_verified,
        'strategy_label': strategy,
        'strategy_screen_verified': screenshot_verified,
        'strategy_user_report_verified': pair in USER_REPORTED_SKILL_STRATEGIES,
        'strategy_static_verified': static_verified,
        'entry_count': len(seq),
        'repeated_entries': sum(n - 1 for n in counts.values()),
        'strict_period': strict_period,
        'behavior_known': False,
        'max_conditions': (
            ai_reference['ai_condition_limit']
            if isinstance(ai_reference, dict) and type(ai_reference.get('ai_condition_limit')) is int
            and 1 <= ai_reference['ai_condition_limit'] <= 1000
            else SKILL_CONDITION_LIMIT_OBSERVED
        ),
    }


def format_skill_observation(state: dict[str, Any] | None) -> str:
    if state is None:
        return '미수집'
    mode = state['mode_raw']
    strategy = state.get('strategy_label')
    if strategy:
        text = f'{strategy} · 조건 {state["entry_count"]}/{state.get("max_conditions", SKILL_CONDITION_LIMIT_OBSERVED)}'
    else:
        text = f'모드 {mode} · 순서 {state["entry_count"]}개'
    if state.get('movement_label'):
        text += f' · 이동 {state["movement_label"]}'
    if state['strict_period'] is not None:
        # This describes identical rows in the saved array, NOT a proven
        # in-game auto-repeat instruction.
        text += f' · 반복 배열 {state["strict_period"]}개'
    elif not strategy and state['repeated_entries']:
        text += f' · 중복 {state["repeated_entries"]}개'
    return text + (' (세부 조건값 미해독)' if strategy else ' (동작 의미 미확정)')


def decode_skill_parameter(parameter_raw: Any, ai_reference: Any) -> dict[str, Any] | None:
    """Tentative 2x decimal packing: role, condition, option -> static rule.

    Every one of the seven parameter values in the 2026-11-21 account ZIP
    maps to an existing BattleSkillAiData row under this transformation.
    Only return a decoded name after validating all three components against
    that static row, never by guessing from raw digits alone.
    """
    role, condition, option, once, _, _, _ = projection(parameter_raw)
    if role is None:
        return None
    if not isinstance(ai_reference, dict):
        return None
    rules = ai_reference.get('ai_target_rules', [])
    if not isinstance(rules, list):
        return None
    if (role not in (2, 4, 6) or condition < 2 or condition > 12
            or option < 2 or option > 99 or any(v % 2 for v in (role, condition, option))):
        return None
    role //= 2
    condition //= 2
    option //= 2
    rule_id = role * 10000 + condition * 100 + option
    match = next((r for r in rules if isinstance(r, dict)
                  and r.get('id') == rule_id), None)
    if not match or not isinstance(match.get('name_ko'), str) or not match['name_ko']:
        return None
    if (match.get('selector_role_raw') != role or
            match.get('condition_id') != condition or
            match.get('selection_index_raw') != option):
        return None
    types = ai_reference.get('ai_conditions', [])
    category = next((r.get('name_ko') for r in types
                     if isinstance(r, dict) and r.get('id') == condition), None) if isinstance(types, list) else None
    return {'rule_id': rule_id, 'role_raw': role, 'condition_id': condition,
            'selection_index': option, 'condition_category': category,
            'name_ko': match['name_ko'], 'mapping_provisional': True,
            'once_only_candidate': bool(once), 'once_only_verified': False}


def format_skill_entries(skill_setting_raw: Any, ai_reference: Any = None) -> str:
    """Read-only skill-order list, joined by *exact* skill ID.

    The game catalog validates skill name/level and available conditions,
    NOT the account's opaque parameter_raw subfields or single-use switches.
    """
    state = analyze_skill_observation(skill_setting_raw, ai_reference)
    if state is None:
        return '수집된 스킬 설정이 없습니다.'
    catalog = ai_reference.get('skill_names', []) if isinstance(ai_reference, dict) else []
    by_id = {
        r['id']:r for r in catalog
        if isinstance(r, dict) and type(r.get('id')) is int
        and isinstance(r.get('name_ko'), str) and r['name_ko'].strip()
    } if isinstance(catalog, list) else {}
    lines = [format_skill_observation(state), '']
    for i, row in enumerate(skill_setting_raw['entries'], 1):
        sid, param = row.get('skill_id'), row.get('parameter_raw')
        static = by_id.get(sid, {}) if type(sid) is int else {}
        name = static.get('name_ko') or (f'스킬 ID {sid}' if type(sid) is int else '스킬 미확인')
        level = static.get('level')
        if type(level) is int and level > 0:
            name += f' Lv.{level}'
        # Do not split opaque decimal integers into pretend condition codes.
        raw = str(param) if type(param) is int and param >= 0 else '미확인'
        detail = decode_skill_parameter(param, ai_reference)
        hint = ''
        if detail is not None:
            category = detail['condition_category']
            label = detail['name_ko']
            hint = f' · {category} / {label}' if category and category != label else f' · {label}'
            if detail['once_only_candidate']:
                hint += ' · 1회 발동 플래그 후보(미확정)'
        lines.append(f'{i:>2}. {name} · 원시 조건 {raw}{hint}')
    variants = skill_setting_raw.get('saved_variants_raw', [])
    if isinstance(variants, list) and variants:
        lines += ['', f'저장된 다른 전략 {len(variants)}개']
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            submode = variant.get('submode_raw')
            entries = variant.get('entries')
            if not isinstance(entries, list):
                continue
            lines.append(f'전략 원시 ID {submode} · 스킬 {len(entries)}개')
            for i, entry in enumerate(entries, 1):
                if isinstance(entry, dict):
                    lines.append(f'  {i}. 스킬 ID {entry.get("skill_id")} · 원시 조건 {entry.get("parameter_raw")}')
    lines += ['', '조건명은 정적 규칙과 2배 인코딩 가설의 일치 결과입니다. 1회 발동 여부는 미해독입니다.']
    return '\n'.join(lines)
