"""Reviewed CalculateData arithmetic with explicit operands, not a runtime evaluator.

No token dereferencing, automatic activation, panel inheritance or damage scoring.
"""
from decimal import Decimal, localcontext
from fractions import Fraction

from ..combat_formula_research import _number
from ..combat_key_effects import REVISION
from .receipts import _int, _shape
from .registry import BY_DOLL

# doll, expression, field3 references, field7 references, output unit
_LIUSHIH_COUNTS = ('2:1:107208013', '2:1:10720501', '2:1:10720511', '2:1:10720502', '2:1:10720512')
LEGACY_FORMULAS = {
    107208011: (1072, '({0}-{0}%60)/60', ('1:pow,0',), (), 'raw_count'),
    10720101: (1072, '900+{0}*50+({1}+{2})*100+({3}+{4})*200', (), _LIUSHIH_COUNTS, 'coefficient_permille'),
    10721401: (1072, '1100+{0}*50+({1}+{2})*100+({3}+{4})*200', (), _LIUSHIH_COUNTS, 'coefficient_permille'),
    103907012: (1039, '{0}*0.3*{1}', ('1:shield_armor,0',), ('3:1:103907012',), 'flat_defense'),
    1083080311: (1083, '{0}*0.03', ('1:pow,0',), (), 'flat_attack_raw'),
    10800811: (1080, '{0}*(1+1*{1})*0.1>(300+300*{1}*1.0d)?(300+300*{1}*1.0d):{0}*(1+1*{1})*0.1', ('1:pow,0',), ('3:1:10800501',), 'flat_attack'),
    108008018: (1080, '{0}<0?({0}*0.5)<-300.0?-300.0:{0}*0.5:0.0', ('1:behit_damage,1',), (), 'raw_behit_damage_permille'),
    10800511: (1080, '(300+{0}*100)*-1', (), ('1:1:10800521',), 'raw_behit_damage_permille'),
}


# Character-owned reviewed expressions, never discovered by reading game files.
ATTRIBUTE_FORMULAS = {fid: (did, *spec)
                      for did, module in BY_DOLL.items()
                      for fid, spec in getattr(module, 'REVIEWED_ATTRIBUTE_FORMULAS', {}).items()}
SHIELD_FORMULAS = {fid: (did, expr, buffs)
                   for did,module in BY_DOLL.items()
                   for fid,(expr,buffs) in getattr(module, 'REVIEWED_SHIELD_FORMULAS', {}).items()}
COMPOUND_FORMULAS = {fid: (did, *spec) for did,module in BY_DOLL.items()
                     for fid,spec in getattr(module, 'REVIEWED_COMPOUND_FORMULAS', {}).items()}
FORMULAS = {fid: (did,expr,f3,f7,unit) for fid,(did,expr,f3,f7,unit,*_) in COMPOUND_FORMULAS.items()} | LEGACY_FORMULAS | {fid: (did,expr,('2:shield_hp_type3,1',),('2:1:10650908',),'raw_shield_count')
                             for fid,(did,expr,_) in SHIELD_FORMULAS.items()} | {fid: (did, expr, (token,), (), unit)
                            for fid, (did, expr, token, unit, *_) in ATTRIBUTE_FORMULAS.items()}


def attribute_formula_details(formula_id):
    if formula_id in COMPOUND_FORMULAS:
        spec = COMPOUND_FORMULAS[formula_id]
        return dict(reference_bases=dict(zip(spec[2],spec[5])),
                    contextual_rank_restriction=list(spec[8]) if spec[8] is not None else None,
                    activation_confirmed=False, attribute_application_confirmed=False,
                    stack_rounding_confirmed=False)
    if formula_id in SHIELD_FORMULAS:
        return dict(reviewed_source_buff_ids=list(SHIELD_FORMULAS[formula_id][2]),
                    activation_confirmed=False, attribute_application_confirmed=False,
                    stack_rounding_confirmed=False)
    if formula_id not in ATTRIBUTE_FORMULAS:
        return {}
    _, _, _, _, basis, role, _, _, _, buffs, ranks = ATTRIBUTE_FORMULAS[formula_id]
    return dict(reviewed_source_buff_ids=list(buffs), reference_basis=basis, reference_role=role,
                contextual_rank_restriction=list(ranks) if ranks is not None else None,
                activation_confirmed=False, attribute_application_confirmed=False)


def raw_formula_references(doll_id, rank):
    from .record_formulas import record_formula_references
    return [dict(formula_id=fid, expression=expr, field3=list(f3), field7=list(f7), output_unit=unit,
                 runtime_binding_confirmed=False, damage_scoring=False, **attribute_formula_details(fid))
            for fid, (did, expr, f3, f7, unit) in FORMULAS.items()
            if did == doll_id and (fid != 1083080311 or rank >= 5)] + record_formula_references(doll_id)


def liushih_raw_coefficient(formula_id, passive_count, low_count, low_key_count, high_count, high_key_count):
    if formula_id not in (10720101, 10721401):
        raise ValueError('류시 계수 수식 ID 불일치')
    return (900 if formula_id == 10720101 else 1100) + passive_count*50 + (low_count+low_key_count)*100 + (high_count+high_key_count)*200


def calculate_formula_operands(*, revision, doll_id, rank, formula_id, operands, confirmed):
    """Calculate raw output for caller-confirmed operand values, no legal-state claim."""
    from .record_formulas import RECORD_FORMULAS, calculate_record_formula
    if type(formula_id) is int and formula_id in RECORD_FORMULAS:
        return calculate_record_formula(revision=revision,doll_id=doll_id,rank=rank,formula_id=formula_id,operands=operands,confirmed=confirmed)
    if revision != REVISION or type(doll_id) is not int or type(formula_id) is not int:
        raise ValueError('원본 리비전 및 인형/수식 ID 필요')
    _int(rank, 0, 6, '돌파')
    if confirmed is not True or formula_id not in FORMULAS:
        raise ValueError('검토된 수식 및 명시적 입력 확인 필요')
    did, expr, f3, f7, unit = FORMULAS[formula_id]
    if did != doll_id or (formula_id == 1083080311 and rank < 5):
        raise ValueError('수식 인형/돌파 불일치')
    _shape(operands, f3+f7)
    values = {k: _number(operands[k], '원본 능력치 입력') for k in f3}
    if formula_id != 108008018 and any(v < 0 for v in values.values()):
        raise ValueError('음수 기준 능력치 금지')
    for k in f7:
        cap = 10 if k == _LIUSHIH_COUNTS[0] else 999 if k in _LIUSHIH_COUNTS else 4 if k == '3:1:103907012' else 1
        if formula_id in COMPOUND_FORMULAS:
            cap = COMPOUND_FORMULAS[formula_id][7][f7.index(k)]
        values[k] = _int(operands[k], 0, cap, '명시 원본 카운트')
    args = [values[k] for k in f3+f7]
    exact = None
    with localcontext() as ctx:
        ctx.prec = 256
        if formula_id == 107208011:
            result = args[0] // 60
        elif formula_id in (10720101, 10721401):
            result = liushih_raw_coefficient(formula_id, *args)
        elif formula_id == 103907012:
            result = args[0]*Decimal('0.3')*args[1]
        elif formula_id == 1083080311:
            result = args[0]*Decimal('0.03')
        elif formula_id == 10800811:
            result = min(args[0]*(1+args[1])*Decimal('0.1'), 300+300*args[1])
        elif formula_id == 108008018:
            result = max(Decimal(-300), min(Decimal(0), args[0]*Decimal('0.5')))
        elif formula_id == 10800511:
            result = -(300+args[0]*100)
        elif formula_id in COMPOUND_FORMULAS:
            mode, *params = COMPOUND_FORMULAS[formula_id][-1]
            a = list(map(Fraction,args))
            if mode == 'lainie':
                base, area = params
                attack, hp, hp_count, *rest = a
                stacks = rest[-1]
                coefficient = base + stacks*Fraction(3,2)
                if area:
                    coefficient -= (rest[0]-1)*2
                exact = (attack*coefficient/10 + hp*hp_count/10)*1000
            elif mode == 'linear_count':
                base, step = params
                exact = Fraction(base)+step*a[0]
            elif mode == 'collapse':
                threshold, base, execute = params
                maximum, current, flag, first, second = a
                if maximum <= 0 or current > maximum:
                    raise ValueError('현재 체력/최대 체력 비율 관측 오류')
                exact = (execute if flag > 0 and current*100 < maximum*threshold else base)*(first+second)
            elif mode == 'remaining_count_cap':
                cap, = params
                exact = max(Fraction(0),min(a[0],cap-a[1]))
            elif mode == 'welrod_record_cap':
                attack_rate, hp_rate = params
                exact = min(a[0]*attack_rate+a[1]*hp_rate, a[2]*8000)
            elif mode == 'hp_growth':
                if a[1] <= 0:
                    raise ValueError('초기 최대 체력은 양수 필요')
                exact = max(Fraction(0),(a[0]-a[1])*100/a[1])
            elif mode == 'welrod_coefficient':
                base, step, cap = params
                exact = min(Fraction(cap),base+a[0]*step)
            elif mode == 'hp_compare':
                if a[1] <= 0 or a[3] <= 0 or a[0]>a[1] or a[2]>a[3]:
                    raise ValueError('현재 체력/최대 체력 비율 관측 오류')
                exact = Fraction(int(a[0]*a[3]>=a[2]*a[1]))
            else:
                raise ValueError('검토되지 않은 복합 산식')
            result = Decimal(exact.numerator)/Decimal(exact.denominator)
        elif formula_id in SHIELD_FORMULAS:
            exact = Fraction(args[0]) / (1000-500*args[1])
            result = Decimal(exact.numerator)/Decimal(exact.denominator)
        else:
            _, _, _, _, _, _, num, den, cap, _, _ = ATTRIBUTE_FORMULAS[formula_id]
            exact = Fraction(args[0])*num/den
            if cap is not None:
                exact = min(exact, cap)
            result = Decimal(exact.numerator)/Decimal(exact.denominator)
    return dict(revision=revision, doll_id=doll_id, rank=rank, formula_id=formula_id,
                expression=expr, operands=values, raw_result=result, output_unit=unit,
                field3=list(f3), field7=list(f7), runtime_binding_confirmed=False,
                **({'exact_raw_fraction': str(exact), 'decimal_approximate': Fraction(result)!=exact} if exact is not None else {}),
                legal_state_confirmed=False, damage_scoring=False, **attribute_formula_details(formula_id),
                scope='Explicit operand arithmetic only; no runtime binding, spawn, stack legality, rounding or final damage confirmed.')
