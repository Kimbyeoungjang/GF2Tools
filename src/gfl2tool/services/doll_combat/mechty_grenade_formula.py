"""Explicit effective operands for the reviewed 1300-permille grenade candidates.

Conditional hit replay only; not an observed game formula or automatic buff inference.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
from copy import deepcopy
from math import ceil
from .acid_matrix_target_modifiers import strong_acid_reduction_permille
from ..combat_formula_research import _number, research_damage_scenario
from .receipts import _shape, _int, _bool
from .acid_schedule_vitals import LIMIT

FORMULA_MODE = 'community_formula_explicit_effective_operands'
EXPLICIT_MODE = 'explicit_final_damage_by_target_and_break'
COEFFICIENT = 1300
FIELDS = ('area_unbroken', 'area_broken', 'basic_unbroken', 'basic_broken')


def _evaluate(raw, enhancement=0, *, coefficient=COEFFICIENT, coefficient_source='RC414_reviewed_literal_candidate'):
    _shape(raw, ('final_attack', 'target_defense', 'damage_bonus_percent',
                 'weakness_count', 'cover_multiplier', 'critical', 'crit_damage_percent') +
           (('crit_rate_percent',) if isinstance(raw, dict) and 'crit_rate_percent' in raw else ()))
    probabilistic = 'crit_rate_percent' in raw
    if probabilistic:
        rate = _number(raw['crit_rate_percent'], '유탄 치명률')
        if raw['critical'] is not None or not 0 <= rate <= 100:
            raise ValueError('유탄 확률 입력은 critical=null 및 치명률 0~100 필요')
        critical = None
    else:
        critical = _bool(raw['critical'])
    names = ('final_attack', 'target_defense', 'damage_bonus_percent', 'cover_multiplier', 'crit_damage_percent')
    values = {k: _number(raw[k], k) for k in names}
    if values['damage_bonus_percent'] < -100:
        raise ValueError('유탄 기본 피해 증감 범위 오류')
    weakness = _int(raw['weakness_count'], 0, 2, '유탄 약점 수')
    with localcontext() as ctx:
        ctx.prec = 256
        effective = values['damage_bonus_percent'] + enhancement
        result = research_damage_scenario(**dict(values, damage_bonus_percent=effective),
            skill_multiplier=str(Decimal(coefficient)/1000), weakness_count=weakness)
    damage = _int(int(result['critical_hit' if critical else 'normal_hit']), 0, LIMIT, '유탄 계산 피해')
    if probabilistic:
        _int(int(result['critical_hit']), 0, LIMIT, '유탄 치명 계산 피해')
    receipt = dict(damage=None if probabilistic else damage, coefficient_permille=coefficient, coefficient_source=coefficient_source,
        operands={**{k: str(v) for k,v in values.items()}, 'weakness_count':weakness, 'critical':critical},
        enhancement_bonus_percent=enhancement, effective_damage_bonus_percent=str(effective),
        exact_damage_before_critical_and_rounding=str(result['damage_before_rounding_exact']),
        normal_hit=int(result['normal_hit']), critical_hit=int(result['critical_hit']),
        model_status='community_research_only', actual_formula_confirmed=False)
    if probabilistic:
        receipt['operands']['crit_rate_percent'] = str(rate)
        receipt['critical_probability'] = str(Fraction(rate)/100)
    return receipt


def configure_formula(spec, targets):
    _shape(spec, ('rows', 'assume_community_formula', 'assume_effective_operands_static_by_kind_and_break',
                  'assume_base_bonus_excludes_optional_grenade_enhancement', 'assume_per_hit_ceiling') +
           tuple(k for k in ('assume_independent_grenade_hits', 'strong_acid_defense', 'night_damage_buffs', 'enemy_buff_defense', 'pre_attack_acid_vulnerability') if isinstance(spec, dict) and k in spec))
    if 'pre_attack_acid_vulnerability' in spec:
        opts = spec['pre_attack_acid_vulnerability']
        _shape(opts, ('assume_base_excludes_341101','assume_separate_resistance_factor','assume_one_round_refresh'))
        if any(v is not True for v in opts.values()):
            raise ValueError('유탄 산성 방어 디버프 연구 가정 필요')
    if 'strong_acid_defense' in spec:
        opts = spec['strong_acid_defense']
        _shape(opts, ('assume_base_defense_excludes_strong_acid','assume_action_start_snapshot'))
        if any(v is not True for v in opts.values()):
            raise ValueError('유탄 강산 방어 연구 가정 필요')
    if 'enemy_buff_defense' in spec:
        opts = spec['enemy_buff_defense']
        _shape(opts, ('assume_base_defense_excludes_buffs','assume_action_start_snapshot'))
        if any(v is not True for v in opts.values()):
            raise ValueError('유탄 적 버프 방어 연구 가정 필요')
    if 'night_damage_buffs' in spec:
        opts = spec['night_damage_buffs']
        _shape(opts, ('assume_base_bonus_excludes_night_bonuses','assume_additive_sleep_and_excitement','assume_action_start_snapshot'))
        if any(v is not True for v in opts.values()):
            raise ValueError('유탄 꿀잠/꿈속 흥분 연구 가정 필요')
    if any(v is not True for k,v in spec.items() if k.startswith('assume_')):
        raise ValueError('유탄 공식 연구 가정 필요')
    rows = spec['rows']
    if type(rows) is not list or len(rows) != len(targets):
        raise ValueError('유탄 전체 대상 공식 입력 필요')
    damage, receipts = {}, {}
    for row in rows:
        _shape(row, ('target_id', *FIELDS))
        tid = _int(row['target_id'], 1, 1000000, '유탄 공식 대상')
        if tid not in targets or tid in damage:
            raise ValueError('유탄 공식 대상 중복/미등록')
        receipts[tid] = {k: _evaluate(row[k]) for k in FIELDS}
        damage[tid] = {k: v['damage'] for k,v in receipts[tid].items()}
    has_probability = any('critical_probability' in v for row in receipts.values() for v in row.values())
    if has_probability != ('assume_independent_grenade_hits' in spec):
        raise ValueError('유탄 독립 치명타 연구 가정/확률 입력 불일치')
    return damage, receipts


def configure_formula_bonus(spec):
    _shape(spec, ('assume_area_grants_while_dream_active','assume_basic_consumes_on_cast',
                  'assume_refresh_through_next_turn','assume_additive_100_percent'))
    if any(v is not True for v in spec.values()):
        raise ValueError('유탄 일반공격 강화 합연산 연구 가정 필요')


def enhanced_formula(receipts):
    enhanced = {tid: {k: _evaluate(row[k]['operands'], 100) for k in ('basic_unbroken','basic_broken')}
                for tid,row in receipts.items()}
    return {tid: {k:v['damage'] for k,v in row.items()} for tid,row in enhanced.items()}, enhanced


def resolve_formula_hit(receipt, decisions, boundary, index, target_id, kind, broken, *, namespace='mechty_grenade'):
    """Resolve a single conditional hit or request a branch before mutating HP."""
    row = deepcopy(receipt)
    if 'critical_probability' not in row:
        return row, None
    probability = Fraction(row['critical_probability'])
    key = (namespace, *boundary, index, target_id, kind, broken)
    if probability in (0, 1):
        critical = bool(probability)
    elif key in (decisions or {}):
        critical = decisions[key]
        if type(critical) is not bool:
            raise ValueError('유탄 치명타 분기 결정 오류')
    else:
        return None, dict(reason='critical_branch_required', decision_key=list(key), rate=str(probability))
    row['operands']['critical'] = critical
    row['damage'] = row['critical_hit' if critical else 'normal_hit']
    row['conditional_critical'] = critical
    return row, None


def apply_strong_acid_defense(receipt, stacks, rank, mode):
    """Recompute only defense attenuation, retaining exact arithmetic and crit odds."""
    stacks = _int(stacks, 0, 15, '유탄 강산 중첩')
    rank = _int(rank, 0, 6, '강산 제공자 돌파')
    if mode not in ('per_stack_percent','single_percent'):
        raise ValueError('유탄 강산 방어 방식 오류')
    row = deepcopy(receipt)
    reduction = strong_acid_reduction_permille(stacks,rank,mode)
    base = Fraction(row.get('enemy_buff_defense',{}).get('effective_defense',row['operands']['target_defense']))
    attack = Fraction(row['operands']['final_attack'])
    defense = base * (1 - Fraction(reduction,1000))
    exact = Fraction(row['exact_damage_before_critical_and_rounding']) * (attack + base) / (attack + defense)
    normal = ceil(exact)
    critical = ceil(exact * Fraction(row['operands']['crit_damage_percent']) / 100)
    probabilistic = 'critical_probability' in row
    damage = critical if row['operands']['critical'] else normal
    if probabilistic:
        _int(critical,0,LIMIT,'유탄 치명 계산 피해')
    _int(damage,0,LIMIT,'유탄 계산 피해')
    row.update(exact_damage_before_critical_and_rounding=str(exact),normal_hit=normal,critical_hit=critical,
               damage=None if probabilistic else damage,
               strong_acid_defense=dict(stacks=stacks,provider_rank=rank,mode=mode,reduction_permille=reduction,
                   base_defense=str(base),effective_defense=str(defense),snapshot='action_start',actual_application_confirmed=False))
    return row


def apply_night_damage_buffs(receipt, sleep_stacks, excitement_stacks):
    """Use the same nominal stack scalars as the direct-hit night ledger."""
    sleep_stacks = _int(sleep_stacks,0,3,'유탄 꿀잠 중첩')
    excitement_stacks = _int(excitement_stacks,0,999,'유탄 꿈속 흥분 중첩')
    enhancement = receipt['enhancement_bonus_percent']
    sleep_bonus = sleep_stacks*10
    excitement_bonus = excitement_stacks*5
    row = _evaluate(receipt['operands'], enhancement+sleep_bonus+excitement_bonus)
    row['enhancement_bonus_percent'] = enhancement
    row['night_damage_buffs'] = dict(sleep_stacks=sleep_stacks,excitement_stacks=excitement_stacks,
        sleep_bonus_percent=sleep_bonus,excitement_bonus_percent=excitement_bonus,
        snapshot='action_start',actual_application_confirmed=False)
    return row


SUPPORT_FIELDS = ('normal_unbroken','normal_broken','leap_unbroken','leap_broken')

def configure_support_formula(spec, targets):
    """Reviewed 500-permille support candidates, with explicit effective operands."""
    _shape(spec, ('rows','assume_community_formula','assume_effective_operands_static_by_kind_and_break',
                  'assume_per_hit_ceiling') + tuple(k for k in ('assume_independent_support_hits','strong_acid_defense','guardian','movement','debuff','enemy_buff_defense') if k in spec))
    if any(v is not True for k,v in spec.items() if k.startswith('assume_')):
        raise ValueError('유탄 지원 공식 연구 가정 필요')
    for key, fields in (('strong_acid_defense',('assume_base_defense_excludes_strong_acid','assume_action_start_snapshot')),
                        ('guardian',('assume_base_bonus_excludes_guardian','assume_action_start_snapshot','assume_additive_30_percent')),
                        ('movement',('assume_base_bonus_excludes_movement','assume_action_start_snapshot','assume_additive_movement_bonus')),
                        ('debuff',('assume_base_bonus_excludes_debuff','assume_action_start_snapshot','assume_additive_debuff_bonus')),
                        ('enemy_buff_defense',('assume_base_defense_excludes_buffs','assume_action_start_snapshot'))):
        if key in spec:
            optional = ('assume_other_counts_exclude_mechty_keys',) if key == 'debuff' and isinstance(spec[key],dict) and 'assume_other_counts_exclude_mechty_keys' in spec[key] else ()
            _shape(spec[key], fields + optional)
            if any(v is not True for v in spec[key].values()):
                raise ValueError('유탄 지원 동적 보정 연구 가정 필요')
    rows=spec['rows']
    if type(rows) is not list or len(rows)!=len(targets):
        raise ValueError('유탄 지원 전체 대상 공식 입력 필요')
    receipts={}
    for row in rows:
        _shape(row, ('target_id', *SUPPORT_FIELDS))
        tid=_int(row['target_id'],1,1000000,'유탄 지원 공식 대상')
        if tid not in targets or tid in receipts:
            raise ValueError('유탄 지원 공식 대상 중복/미등록')
        receipts[tid]={k:_evaluate(row[k],coefficient=500,coefficient_source='RC184_RC327_reviewed_support_candidate') for k in SUPPORT_FIELDS}
    has_probability=any('critical_probability' in v for row in receipts.values() for v in row.values())
    if has_probability != ('assume_independent_support_hits' in spec):
        raise ValueError('유탄 지원 독립 치명타 연구 가정/확률 입력 불일치')
    return receipts

def apply_support_guardian(receipt, remaining):
    remaining=_int(remaining,0,2,'꿈속 수호자 잔여 턴')
    bonus=30 if remaining else 0
    row=_evaluate(receipt['operands'],bonus,coefficient=500,coefficient_source=receipt['coefficient_source'])
    row['guardian']=dict(parent_buff_id=105107,temporary_child_buff_id=1051072,remaining=remaining,
                         bonus_percent=bonus,snapshot='action_start',actual_application_confirmed=False)
    return row


def apply_support_movement(receipt, remaining):
    """Apply the shared-turn residual movement candidate before defense and rounding."""
    remaining = _int(remaining, 0, 10, '페리티아 잔여 이동력')
    bonus = min(remaining, 3) * 10
    row = _evaluate(receipt['operands'], receipt['enhancement_bonus_percent'] + bonus,
                    coefficient=500, coefficient_source=receipt['coefficient_source'])
    if 'guardian' in receipt:
        row['guardian'] = deepcopy(receipt['guardian'])
    row['movement'] = dict(remaining=remaining, bonus_percent=bonus, snapshot='action_start',
                           actual_application_confirmed=False)
    return row


def apply_support_debuff(receipt, count, key_count=None):
    """RC398 leap-only target debuff bonus; call before defense adjustments."""
    count = _int(count, 0, 66, '페리티아 대상 디버프 수')
    base_count = count
    if key_count is not None:
        count += _int(key_count, 0, 2, '미슈티 키 디버프 수')
    bonus = min(count, 5) * 5
    row = _evaluate(receipt['operands'], receipt['enhancement_bonus_percent'] + bonus,
                    coefficient=500, coefficient_source=receipt['coefficient_source'])
    for key in ('guardian','movement'):
        if key in receipt:
            row[key] = deepcopy(receipt[key])
    row['debuff'] = dict(count=count, bonus_percent=bonus, snapshot='action_start',
                         actual_application_confirmed=False)
    if key_count is not None:
        row['debuff'].update(base_count=base_count,mechty_key_count=key_count)
    return row


def apply_support_enemy_defense(receipt, flat):
    """Add remaining positive buff defense before any strong-acid reduction."""
    flat = _int(flat, 0, 64000000, '유탄 적 버프 방어력')
    row = deepcopy(receipt)
    base = Fraction(row['operands']['target_defense'])
    attack = Fraction(row['operands']['final_attack'])
    defense = base + flat
    exact = Fraction(row['exact_damage_before_critical_and_rounding']) * (attack + base) / (attack + defense)
    normal = ceil(exact)
    critical = ceil(exact * Fraction(row['operands']['crit_damage_percent']) / 100)
    probabilistic = 'critical_probability' in row
    damage = critical if row['operands']['critical'] else normal
    if probabilistic:
        _int(critical,0,LIMIT,'유탄 치명 계산 피해')
    _int(damage,0,LIMIT,'유탄 계산 피해')
    row.update(exact_damage_before_critical_and_rounding=str(exact),normal_hit=normal,critical_hit=critical,
               damage=None if probabilistic else damage,
               enemy_buff_defense=dict(flat_defense=flat,base_defense=str(base),effective_defense=str(defense),
                   snapshot='action_start',actual_application_confirmed=False))
    return row


def apply_grenade_vulnerability(receipt):
    """341101: nominal poison resistance -250; separate 1.25 factor hypothesis."""
    row = deepcopy(receipt)
    exact = Fraction(row['exact_damage_before_critical_and_rounding']) * Fraction(5,4)
    normal, critical = ceil(exact), ceil(exact * Fraction(row['operands']['crit_damage_percent']) / 100)
    probabilistic = 'critical_probability' in row
    damage = critical if row['operands']['critical'] else normal
    _int(damage,0,LIMIT,'유탄 산성 방어 디버프 피해')
    if probabilistic:
        _int(critical,0,LIMIT,'유탄 산성 방어 디버프 치명 피해')
    row.update(exact_damage_before_critical_and_rounding=str(exact),normal_hit=normal,critical_hit=critical,
               damage=None if probabilistic else damage,
               acid_vulnerability=dict(buff_id=341101,resistance_permille=-250,factor='5/4',actual_application_confirmed=False))
    return row


def apply_grenade_terrain_weakness(receipt):
    """Add one distinct acid weakness without rounding intermediate damage."""
    row = deepcopy(receipt)
    base = row['operands']['weakness_count']
    if base >= 2:
        raise ValueError('독장 유탄 약점 중복 또는 상한 초과')
    exact = Fraction(row['exact_damage_before_critical_and_rounding']) * Fraction(11+base,10+base)
    normal = ceil(exact)
    critical = ceil(exact * Fraction(row['operands']['crit_damage_percent']) / 100)
    probabilistic = 'critical_probability' in row
    damage = critical if row['operands']['critical'] else normal
    _int(damage,0,LIMIT,'독장 유탄 피해')
    if probabilistic:
        _int(critical,0,LIMIT,'독장 유탄 치명 피해')
    row.update(exact_damage_before_critical_and_rounding=str(exact),normal_hit=normal,critical_hit=critical,
               damage=None if probabilistic else damage,
               terrain_weakness=dict(terrain_id=51100,base_count=base,effective_count=base+1,
                   snapshot='pre_cast',actual_application_confirmed=False))
    return row
