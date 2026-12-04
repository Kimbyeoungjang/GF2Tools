"""Display-derived reference contributions, never a raw #ID evaluator.

Only one observed stack is supported; a hit explicitly supplies an unbuffed
basis, its owner, and the current grant occurrence. No recursive panel lookup.
"""
from decimal import Decimal, localcontext
from ..combat_formula_research import _number
from .receipts import _int, _shape

# name, basis kind, basis owner, percent, raw property index, destination
REFERENCE_RULES = {
    103907012: ('방위 지원', 'base_defense', 'source', 30, 0, 'defense_flat'),
    1083080311: ('시종 공명', 'initial_attack', 'recipient', 3, 1, 'attack_flat'),
}
REFERENCE_BASIS_FIELD = 'reference_bases'
FIELDS = ('recipient_id', 'buff_id', 'source_unit_id', 'grant_occurrence', 'basis_unit_id', 'basis_kind', 'value')


def basis_rows(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 24:
        raise ValueError('참조 기준 능력치 목록 1~24개 필요')
    rows = {}
    for row in value:
        _shape(row, FIELDS)
        for key in ('recipient_id', 'source_unit_id', 'grant_occurrence', 'basis_unit_id'):
            _int(row[key], 1, 1000000, key)
        bid = _int(row['buff_id'], 1, 10**12, '버프 ID')
        if bid not in REFERENCE_RULES:
            raise ValueError('검토된 참조 버프 ID 필요')
        key = (row['recipient_id'], bid)
        if key in rows:
            raise ValueError('참조 기준 능력치 중복')
        amount = _number(row['value'], '참조 기준 능력치')
        if amount < 0 or (REFERENCE_RULES[bid][1] == 'initial_attack' and amount == 0):
            raise ValueError('참조 기준 능력치 범위 오류')
        rows[key] = dict(row, value=amount)
    return rows


def resolve_reference_scalars(snapshot, participants, supplied, seen):
    """Return isolated hit rows; fail closed on unused/stale/missing operands.

    `seen` is local to one comparison, pinning immutable caller-declared bases.
    The original replay remains unresolved; projection is local to each hit.
    """
    rows = basis_rows(supplied)
    result = dict(snapshot)
    pending = dict(seen)
    for uid in participants:
        if uid not in snapshot:
            continue
        original = snapshot[uid]
        buffs = []
        unresolved = list(original['unresolved_buffs'])
        totals = {}
        for buff in original['active_buffs']:
            bid = buff['buff_id']
            if bid in REFERENCE_RULES:
                rule = REFERENCE_RULES[bid]
                row = rows.pop((uid, bid), None)
                if row is None:
                    raise ValueError('활성 참조 버프 기준 능력치 누락')
                if buff['stacks'] != 1:
                    raise ValueError('참조 버프 1스택만 지원')
                basis_unit = buff['source_unit_id'] if rule[2]=='source' else uid
                if (row['source_unit_id'] != buff['source_unit_id'] or
                    row['grant_occurrence'] != buff.get('reference_grant_occurrence') or
                    row['basis_unit_id'] != basis_unit or row['basis_kind'] != rule[1]):
                    raise ValueError('참조 버프 제공자·부여 시점·기준 소유자 불일치')
                key = (basis_unit, rule[1])
                amount = row['value']
                if key in pending and pending[key] != amount:
                    raise ValueError('동일 초기/기초 능력치 입력 불일치')
                pending[key] = amount
                with localcontext() as ctx:
                    ctx.prec = 256
                    effects = [dict(property_index=rule[4], channel=rule[5], value=amount*rule[3]/100,
                                    basis_kind=rule[1], basis_unit_id=basis_unit, basis_value=amount,
                                    grant_occurrence=row['grant_occurrence'], reference_value_evaluated=False)]
                if bid == 1083080311:
                    effects.insert(0, dict(property_index=0, channel='outgoing_damage_percent', value=Decimal(30)))
                buff = dict(buff, scalar_subset=effects, scalar_scope='display_reference_single_stack_assumed')
                unresolved.remove(bid)
            buffs.append(buff)
            for scalar in buff['scalar_subset']:
                ch = scalar['channel']
                with localcontext() as ctx:
                    ctx.prec = 256
                    totals[ch] = totals.get(ch, Decimal(0)) + scalar['value']
        result[uid] = dict(original, active_buffs=buffs, unresolved_buffs=unresolved,
                           additive_scalar_subset=totals if not unresolved and not original['possible_conflicts'] else None)
    if rows:
        raise ValueError('현재 관측에 사용되지 않는 참조 기준 능력치')
    seen.update(pending)
    return result
