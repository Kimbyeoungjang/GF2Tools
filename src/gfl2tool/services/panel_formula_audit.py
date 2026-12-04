"""Compare *user-entered* GF2 panel observations against competing hypotheses.

This module contains no account collector and makes no authoritative claim about
GF2 combat mechanics.  A matching model is only consistent with the entered
observations; it is never automatically promoted into optimizer production.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING
from typing import Mapping, Sequence

from .combat_formula_research import _number

MAX_OBSERVATIONS = 200
MAX_NAME_LENGTH = 80
PANEL_FIELDS = frozenset({
    'snapshot', 'fixed', 'bonus_percent', 'flat_after_percent',
    'observed_panel_attack', 'battle_buff_percent', 'observed_battle_attack',
})


def _measured_number(value, field: str, *, maximum: Decimal | None = None,
                     minimum: Decimal = Decimal(0)) -> Decimal:
    n = _number(value, field)
    if n < minimum or (maximum is not None and n > maximum):
        raise ValueError(f'{field}: 허용 범위 외')
    return n


def _normalize(observations: Sequence[Mapping]) -> list[dict]:
    if isinstance(observations, (str, bytes, dict)) or not isinstance(observations, (list, tuple)):
        raise ValueError('관측값 목록이 필요합니다')
    if not 1 <= len(observations) <= MAX_OBSERVATIONS:
        raise ValueError(f'관측값은 1~{MAX_OBSERVATIONS}개여야 합니다')
    parsed = []
    for n, row in enumerate(observations, 1):
        if not isinstance(row, Mapping) or set(row) - PANEL_FIELDS:
            raise ValueError(f'{n}행: 지원하지 않는 필드가 있습니다')
        required = ('fixed', 'bonus_percent', 'flat_after_percent', 'observed_panel_attack')
        if any(row.get(field) is None or row.get(field) == '' for field in required):
            raise ValueError(f'{n}행: 필요한 수치가 누락됐습니다')
        name = row.get('snapshot') or f'case-{n}'
        if not isinstance(name, str) or len(name) > MAX_NAME_LENGTH:
            raise ValueError(f'{n}행: 관측값 이름이 잘못됐습니다')
        fixed = _measured_number(row['fixed'], '고정 공격력')
        bonus = _measured_number(row['bonus_percent'], '공격 보너스',
                                 minimum=Decimal(-100), maximum=Decimal(100_000))
        flat = _measured_number(row['flat_after_percent'], '추가 고정 공격력')
        panel = _measured_number(row['observed_panel_attack'], '관측 정비실 공격력')
        raw_battle = row.get('observed_battle_attack')
        has_battle = raw_battle is not None and raw_battle != ''
        has_buff = row.get('battle_buff_percent') not in (None, '')
        if has_battle != has_buff:
            raise ValueError(f'{n}행: 전투 공격력과 전투 버프는 함께 지정해야 합니다')
        battle = (_measured_number(raw_battle, '관측 전투 공격력') if has_battle else None)
        buff = (_measured_number(row['battle_buff_percent'], '전투 버프',
                                 minimum=Decimal(-100), maximum=Decimal(100_000)) if has_buff
                else None)
        parsed.append({
            'snapshot': name, 'fixed': fixed, 'bonus': bonus, 'flat': flat,
            'panel': panel, 'battle': battle, 'battle_buff': buff,
        })
    return parsed


def _ceil(n: Decimal, enabled: bool) -> Decimal:
    return n.to_integral_value(rounding=ROUND_CEILING) if enabled else n


def compare_panel_observations(observations: Sequence[Mapping], *,
                               tolerance: str | Decimal = '0.01') -> dict:
    """Rank emblem order × displayed-panel / hidden-prebattle / in-battle rounding.

    Inputs are manually observed, already resolved fixed/percentage components.
    Missing keys, hidden passives, skill buffs or a mistaken component value
    can cause EVERY candidate to fail. No hidden unknown is fitted away.

    Tolerance is ABSOLUTE attack units per measurement, inclusive.  `status`
    describes internal consistency, never a game-mechanics verification.
    """
    rows = _normalize(observations)
    limit = _measured_number(tolerance, '허용 오차', maximum=Decimal(100))
    has_battle = any(row['battle'] is not None for row in rows)
    options = []
    for position in ('after_percent', 'inside_percent'):
        for display_ceiling in (False, True):
            for prebattle_ceiling in ((False, True) if has_battle else (False,)):
                for battle_ceiling in ((False, True) if has_battle else (False,)):
                    comparisons = []
                    for row in rows:
                        base = (row['fixed'] * (1 + row['bonus'] / 100) + row['flat']
                                if position == 'after_percent' else
                                (row['fixed'] + row['flat']) * (1 + row['bonus'] / 100))
                        predicted_panel = _ceil(base, display_ceiling)
                        delta_panel = predicted_panel - row['panel']
                        entry = {
                            'snapshot': row['snapshot'],
                            'predicted_panel': predicted_panel,
                            'panel_error': delta_panel,
                        }
                        if row['battle'] is not None:
                            # The public guide distinguishes displayed panel decimals
                            # from a hidden ceil BEFORE applying in-battle buffs.
                            predicted_battle = _ceil(
                                _ceil(base, prebattle_ceiling) *
                                (1 + row['battle_buff'] / 100), battle_ceiling)
                            entry['predicted_battle'] = predicted_battle
                            entry['battle_error'] = predicted_battle - row['battle']
                        comparisons.append(entry)
                    errors = ([abs(m['panel_error']) for m in comparisons] +
                              [abs(m['battle_error']) for m in comparisons if 'battle_error' in m])
                    options.append({
                        'emblem_position': position,
                        'display_ceiling': display_ceiling,
                        'prebattle_ceiling': prebattle_ceiling if has_battle else None,
                        'battle_ceiling': battle_ceiling if has_battle else None,
                        'consistent': all(error <= limit for error in errors),
                        'max_absolute_error': max(errors),
                        'total_absolute_error': sum(errors, Decimal(0)),
                        'measurements': comparisons,
                    })
    options.sort(key=lambda m: (m['max_absolute_error'], m['total_absolute_error'],
                                m['emblem_position'], m['display_ceiling'], str(m['prebattle_ceiling']), str(m['battle_ceiling'])))
    matching = [o for o in options if o['consistent']]
    if not matching:
        status = 'no_matching_hypothesis'
    elif len(matching) == 1:
        status = 'one_consistent_hypothesis_not_verified'
    else:
        status = 'ambiguous_multiple_hypotheses'
    notes = []
    if all(row['flat'] * row['bonus'] == 0 for row in rows):
        notes.append('추가 고정 공격력과 공격 보너스가 모두 0이 아닌 관측이 있어야 가산 순서를 구별할 수 있습니다.')
    if not has_battle:
        notes.append('전투 공격력 관측이 없어 전투 단계 올림 여부는 비교하지 않았습니다.')
    if not matching:
        notes.append('입력 누락, 숨은 효과, 전투 조건 또는 후보 외 산식이 원인일 수 있습니다.')
    return {
        'status': status,
        'source_and_certainty': 'user-provided observations / competing unverified hypotheses',
        'observations': len(rows),
        'battle_observations': sum(r['battle'] is not None for r in rows),
        'tolerance': limit,
        'consistent_hypotheses': len(matching),
        'hypotheses': options,
        'notes': notes,
    }
