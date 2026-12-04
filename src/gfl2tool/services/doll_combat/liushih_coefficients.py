"""Opt-in display model for Liushih's own basic attack, not raw # evaluation."""
from decimal import Decimal, localcontext

from ..combat_formula_research import _number
from .receipts import _shape
from .raw_formula_operands import liushih_raw_coefficient
from .sentinel_liushih import DOLL_ID, BASIC_COEFFICIENT_RULE, SINGLE_COEFFICIENT_RULES


def select_liushih_basic(member, selection):
    _shape(selection, ('rank', 'skill_id', 'liushih_initial_attack'))
    sid, base, step, increment, cap = BASIC_COEFFICIENT_RULE
    if (member['doll_id'] != DOLL_ID or type(selection['skill_id']) is not int
            or selection['skill_id'] != sid or type(selection['rank']) is not int
            or selection['rank'] != member['rank'] or not 0 <= member['rank'] <= 6):
        raise ValueError('류시 자신의 현재 돌파 일반공격만 지원')
    initial = _number(selection['liushih_initial_attack'], '류시 초기 공격력')
    if initial <= 0:
        raise ValueError('류시 초기 공격력 양수 필요')
    with localcontext() as ctx:
        ctx.prec = 256
        passive = min(cap, (initial // step) * increment)
        multiplier = Decimal(liushih_raw_coefficient(sid, passive / increment, 0, 0, 0, 0)) / Decimal(1000)
    return dict(mode='liushih_display_additive_candidate', components=[multiplier],
                damage_bonus_percent=Decimal(0), source=dict(initial_attack=initial,
                    base_coefficient_percent=base, passive_coefficient_pp=passive,
                    raw_reference_evaluated=False, runtime_formula_confirmed=False))


def project_liushih_single(row, *, attacker, rank, multiplier):
    """Isolate just the observed Single buff; do not resolve other unknowns."""
    if row is None:
        return row, multiplier, Decimal(0), None
    active = [b for b in row['active_buffs'] if b['buff_id'] in SINGLE_COEFFICIENT_RULES]
    if not active:
        return row, multiplier, Decimal(0), None
    if len(active) != 1 or row['possible_conflicts']:
        raise ValueError('류시 단일 버프 혼합 중첩 미확정')
    buff = active[0]
    bid = buff['buff_id']
    pp, crit, ranks = SINGLE_COEFFICIENT_RULES[bid]
    stacks = buff['stacks']
    if buff['source_unit_id'] != attacker or rank not in ranks or type(stacks) is not int or not 1 <= stacks <= 999:
        raise ValueError('류시 단일 버프 제공자·돌파·스택 불일치')
    if bid not in row['unresolved_buffs']:
        raise ValueError('류시 단일 버프 중복 수치화 금지')
    unresolved = [b for b in row['unresolved_buffs'] if b != bid]
    remaining = [b for b in row['active_buffs'] if b['buff_id'] != bid]
    totals = {}
    with localcontext() as ctx:
        ctx.prec = 256
        for b in remaining:
            for scalar in b['scalar_subset']:
                ch = scalar['channel']
                totals[ch] = totals.get(ch, Decimal(0)) + scalar['value']
        adjusted = multiplier + Decimal(pp * stacks)/100
    projected = dict(row, active_buffs=remaining, unresolved_buffs=unresolved,
                     additive_scalar_subset=None if unresolved else totals)
    return projected, adjusted, Decimal(crit * stacks), dict(buff_id=bid,
        source_unit_id=attacker, observed_stacks=stacks, coefficient_bonus_pp=pp*stacks,
        critical_rate_bonus_pp=crit*stacks, raw_reference_evaluated=False)
