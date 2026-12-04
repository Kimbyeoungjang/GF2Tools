"""Bind validated account directive positions to explicitly confirmed actions.

No inference of game AI, target eligibility, skill variants, or once flags.
"""
from copy import deepcopy

from gf2_account_import.skill_parameters import projection
from gf2_account_import.skill_strategy_order import conditional_directive_status

from .receipts import _shape, _int
from .team_round_search import expand_action_library
from .team_priority import plan_team_timeline
from .team_target_policy import validate_target_group
from .profile import _rank_catalog, reviewed_cast_skills
from .registry import BY_DOLL
from .team_resources import DEDICATED
from .skill_sources import replacement_references


def _observed_ranks(bundle):
    return {int(r['doll_id']): int(r['rank']) for r in bundle.rows['dolls.csv']
            if r['rank'] and r.get('rank_reference_status') == 'catalog_consistent'}


def inspect_account_directives(bundle):
    """Return positional evidence and compatibility, not executable AI rules."""
    ranks = _observed_ranks(bundle)
    grades = _rank_catalog()[0]
    progress = {int(r['doll_id']): r for r in bundle.rows['doll_progress.csv']}
    rows = []
    for source in sorted(bundle.rows['doll_skills.csv'], key=lambda r: (int(r['doll_id']), int(r['position']))):
        did, sid = int(source['doll_id']), int(source['skill_id'])
        rank = ranks.get(did)
        raw = int(source['parameter_raw']) if source['parameter_raw'] else None
        if rank is None:
            status = 'rank_unobserved'
        elif did in DEDICATED:
            status = 'dedicated_path'
        elif sid in {r['skill_id'] for r in grades[did, rank]}:
            status = 'reviewed_general_cast' if sid in reviewed_cast_skills(BY_DOLL[did]) else 'unreviewed_cast'
        elif any(sid in ref['variant_skill_ids'] for ref in replacement_references(did, rank)):
            status = 'variant_reference_only'
        else:
            status = 'no_exact_current_reference'
        p = progress[did]
        rows.append(dict(doll_id=did, rank=rank, position=int(source['position']), skill_id=sid,
                         parameter_raw=raw, once_flag_candidate=projection(raw)[3],
                         submode_raw=int(p['skill_submode_raw']) if p['skill_submode_raw'] else None,
                         active_variant_position=int(p['skill_active_variant_position']) if p['skill_active_variant_position'] else None,
                         compatibility=status))
    return dict(entries=rows, scope='Active CSV slots only; compatibility is not readiness or game AI.')


def _actual_skill(action):
    candidate = action.get('candidate')
    if candidate:
        return (candidate['replacement']['selection']['skill_id']
                if candidate.get('replacement') else candidate['skill_id'])
    if 'dedicated' in action:
        return action['dedicated']['skill_id']
    if action.get('tololo_attacks'):
        return action['tololo_attacks'][0]['hit']['selection']['skill_id']
    return None


def _automatic_positions(entry, expected, rows, actions, unit):
    """Copy exact active slot evidence; ambiguity requires an explicit choice."""
    overrides = entry.get('slot_choices', [])
    if not isinstance(overrides, list) or len(overrides) > len(expected):
        raise ValueError('자동 연결의 명시 슬롯 선택 목록 오류')
    choices = {}
    for override in overrides:
        _shape(override, ('position', 'choice'))
        pos = _int(override['position'], 1, 1000000, '계정 슬롯')
        if pos not in expected or pos in choices:
            raise ValueError('현재 계정 슬롯에만 명시 선택 가능')
        choices[pos] = override['choice']
    result = []
    for pos in expected:
        if pos not in rows:
            raise ValueError('계정 슬롯 초과: 자동 반복하지 않음')
        source = rows[pos]
        sid = int(source['skill_id'])
        if pos in choices:
            choice = deepcopy(choices[pos])
        else:
            candidates = [aid for aid, action in actions.items()
                          if action['unit_id'] == unit and _actual_skill(action) == sid]
            if len(candidates) != 1:
                raise ValueError(f'계정 슬롯 {pos}: 정확한 행동 후보 {len(candidates)}개, 명시 선택 필요')
            choice = candidates[0]
        result.append(dict(position=pos, skill_id=sid,
                           parameter_raw=int(source['parameter_raw']) if source['parameter_raw'] else None,
                           choice=choice))
    return result


def plan_account_directives(bundle, *, scenario, once_only, round_bindings=None, round_orders=None):
    """Replay explicit bindings or uniquely bind confirmed active slots to supplied actions."""
    if (round_bindings is None) == (round_orders is None):
        raise ValueError('명시 슬롯 연결 또는 자동 연결 행동 순서 중 하나 필요')
    automatic = round_orders is not None
    if automatic:
        round_bindings = round_orders
    if not isinstance(scenario, dict) or set(scenario) - {'action_library'} != {
            'revision', 'members', 'model', 'tololo_initial', 'events', 'rounds'}:
        raise ValueError('계정 정책 시나리오 형식 오류')
    rounds = expand_action_library(scenario['rounds'], scenario.get('action_library'))
    if not isinstance(rounds, list) or not 1 <= len(rounds) <= 4:
        raise ValueError('계정 정책 1~4턴 필요')
    if not isinstance(round_bindings, list) or len(round_bindings) != len(rounds):
        raise ValueError('턴별 계정 정책 연결 필요')
    progress = {int(r['doll_id']): r for r in bundle.rows['doll_progress.csv']}
    ranks = _observed_ranks(bundle)
    skill_rows = {}
    for row in bundle.rows['doll_skills.csv']:
        did = int(row['doll_id'])
        pos = int(row['position'])
        entries = skill_rows.setdefault(did, {})
        if pos in entries:
            raise ValueError('계정 지침 위치 중복')
        entries[pos] = row
    roster = {}
    for member in scenario['members']:
        _shape(member, ('unit_id', 'doll_id', 'rank'))
        unit = _int(member['unit_id'], 1, 1000000, '정책 인형')
        did = _int(member['doll_id'], 1, 1000000, '계정 인형')
        rank = _int(member['rank'], 0, 6, '계정 돌파')
        if unit in roster or did in roster.values() or ranks.get(did) != rank:
            raise ValueError('계정 소유 인형 또는 현재 돌파 불일치')
        roster[unit] = did
    slots, evidence = [], []
    cursors, modes = {}, {}
    for offset, (plan, bindings) in enumerate(zip(rounds, round_bindings), 1):
        if not isinstance(bindings, list) or len(bindings) != plan['action_count']:
            raise ValueError('턴별 정책 인형 수 불일치')
        actions = {a['id']: a for a in plan['actions']}
        if len(actions) != len(plan['actions']):
            raise ValueError('턴별 행동 ID 중복')
        used_units, turn_slots = set(), []
        for entry in bindings:
            if automatic:
                fields = ('unit_id', 'mode', 'submode_raw', 'confirmed')
                _shape(entry, fields + ('slot_choices',) if isinstance(entry, dict) and 'slot_choices' in entry else fields)
            else:
                _shape(entry, ('unit_id', 'mode', 'submode_raw', 'positions', 'confirmed'))
            unit = _int(entry['unit_id'], 1, 1000000, '정책 인형')
            if unit not in roster or unit in used_units or entry['confirmed'] is not True:
                raise ValueError('계정 정책 소유자 또는 명시 확인 필요')
            used_units.add(unit)
            did = roster[unit]
            row = progress.get(did)
            rows = skill_rows.get(did, {})
            if (not row or row['skill_present'] != '1' or not row['skill_submode_raw']
                    or not row['skill_active_variant_position'] or not rows
                    or len(rows) != int(row['skill_active_entry_count'])
                    or set(rows) != set(range(1, len(rows) + 1))):
                raise ValueError('활성 계정 지침 누락 또는 위치 불일치')
            submode = _int(entry['submode_raw'], 1, 65535, '계정 지침 하위 모드')
            mode = entry['mode']
            if submode != int(row['skill_submode_raw']) or mode not in ('timeline', 'priority'):
                raise ValueError('계정 지침 모드 불일치')
            observed = conditional_directive_status(int(row['skill_mode_raw']) if row['skill_mode_raw'] else None)
            if observed == 'time_sequence_observed' and mode != 'timeline':
                raise ValueError('관측된 시간 순서 지침과 모드 충돌')
            if unit in modes and modes[unit] != mode:
                raise ValueError('전투 도중 계정 지침 모드 변경 금지')
            modes[unit] = mode
            expected = [cursors.get(unit, 0) + 1] if mode == 'timeline' else list(range(1, len(rows) + 1))
            positions = _automatic_positions(entry, expected, rows, actions, unit) if automatic else entry['positions']
            if not isinstance(positions, list) or not positions:
                raise ValueError('확인된 계정 슬롯 연결 필요')
            if len(positions) != len(expected):
                raise ValueError('시간 순서 다음 슬롯 또는 전체 우선순위 배열 필요')
            choices, trace = [], []
            for binding, pos in zip(positions, expected):
                _shape(binding, ('position', 'skill_id', 'parameter_raw', 'choice'))
                if _int(binding['position'], 1, 1000000, '계정 슬롯') != pos or pos not in rows:
                    raise ValueError('계정 슬롯 건너뛰기·반복·초과 금지')
                source = rows[pos]
                sid = _int(binding['skill_id'], 1, 1000000000, '계정 스킬')
                raw = int(source['parameter_raw']) if source['parameter_raw'] else None
                if (sid != int(source['skill_id']) or binding['parameter_raw'] != raw
                        or (raw is not None and type(binding['parameter_raw']) is not int)):
                    raise ValueError('계정 스킬 또는 원시 조건 변경됨')
                choice = binding['choice']
                ids = [choice] if isinstance(choice, str) else validate_target_group(choice, actions, unit)
                for aid in ids:
                    action = actions.get(aid)
                    if not action or action['unit_id'] != unit:
                        raise ValueError('계정 슬롯과 시전 소유자 불일치')
                    actual = _actual_skill(action)
                    if sid != actual:
                        raise ValueError('계정 슬롯과 실제 시전 스킬 ID 불일치')
                choices.append(deepcopy(choice))
                trace.append(dict(position=pos, skill_id=sid, parameter_raw=raw,
                                  once_flag_candidate=projection(raw)[3], action_ids=ids))
            if mode == 'timeline':
                cursors[unit] = expected[0]
            turn_slots.append(dict(unit_id=unit, choices=choices))
            evidence.append(dict(round_offset=offset, unit_id=unit, doll_id=did, mode=mode,
                                 submode_raw=submode, active_variant_position=int(row['skill_active_variant_position']),
                                 slots=trace))
        slots.append(turn_slots)
    result = plan_team_timeline(scenario=scenario, round_slots=slots, once_only=once_only)
    result['account_directive_bindings'] = evidence
    if automatic:
        result['account_binding_scope'] = 'Unique exact skill matches or explicit slot choices; no inferred target or condition.'
    result['account_policy_scope'] = ('Validated active CSV positions; caller-confirmed mode, target and once-only semantics. '
                                      'No inferred game AI, movement, looping or saved-variant activation.')
    return result


def plan_account_loadout_directives(bundle, *, account, once_only, round_bindings=None, round_orders=None,
                                    panel_session=None, protocol=None):
    """Prepare the same validated account loadout used by round search, then bind policy.

    The optional dummy plan represents only the completed chosen path, not a
    prediction that the game will choose it. Never substitute a best path.
    """
    from .team_account import prepare_account_round_input
    from .dummy_validation import select_dummy_path, _protocol
    required = {'revision', 'doll_ids', 'model', 'tololo_initial', 'events', 'rounds',
                'confirm_equipment', 'confirm_phenomena'}
    optional = {'action_library', 'account_panel_doll_ids', 'confirmed_account_panel_no_overlap',
                'confirmed_static_callback_panels'}
    if not isinstance(account, dict) or not required <= set(account) <= required | optional:
        raise ValueError('계정 장착 정책 시나리오 형식 오류')
    if protocol is not None:
        _protocol(protocol)
    args = deepcopy(account)
    if panel_session is not None:
        args['panel_session'] = panel_session
    prepared = prepare_account_round_input(bundle, **args)
    scenario = prepared['scenario']
    result = plan_account_directives(bundle, scenario=scenario,
                                     round_bindings=round_bindings, round_orders=round_orders, once_only=once_only)
    dummy = None
    if protocol is not None and result['status'] == 'replayed':
        dummy = select_dummy_path(scenario=scenario, path=result['selected_path'], protocol=protocol)
        if dummy['path_engine_delta'] != result['policy_expected_damage']:
            raise ValueError('정책 경로와 검증 재생 피해 불일치')
    return dict(result=result, loadout_coverage=prepared['loadout_coverage'],
                panel_coverage=prepared['panel_coverage'], registration_count=prepared['registration_count'],
                account_scope=prepared['scope'], dummy_validation=dummy,
                dummy_status=('not_requested' if protocol is None else
                              'prepared_selected_path' if dummy is not None else 'policy_incomplete'))
