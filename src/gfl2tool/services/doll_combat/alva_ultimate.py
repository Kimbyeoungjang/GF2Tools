"""Alva's observed ultimate: displayed spend, raw operand, and isolated conversion.

No automatic cast, runtime operand binding, or grant to other allies is assumed.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
from .receipts import _shape, _int, _bool
from .support_alva import SHIELD_EFFECT_BY_RANK, compare_damage_shield, compare_shield_enhancements
from .makiatto_alva import damage_observation
from ..combat_scenarios import _panel, _hit, _EFFECTS
from ..combat_formula_research import _number


def ultimate_observations(module, allowed, state, rank):
    _shape(state, ('skill_id', 'provider_id', 'target_id', 'distance', 'points_before', 'points_after',
                   'spent_points', 'isolated_spend_observed', 'raw_potential_operand', 'panel',
                   'target_defense', 'weakness_count', 'cover_multiplier', 'effects', 'damage', 'conversions'))
    sid = _int(state['skill_id'], 1, 10**10, '결전기')
    if sid != (10650401 if rank < 2 else 10650402) or sid not in allowed:
        raise ValueError('현재 돌파의 설역의 레퀴엠 필요')
    provider = _int(state['provider_id'], 1, 1000000, '앨바 ID')
    target = _int(state['target_id'], 1, 1000000, '적 ID')
    distance = _int(state['distance'], 0, 8, '관측 거리')
    before = _int(state['points_before'], 1, 1000, '시전 전 지수')
    spent = _int(state['spent_points'], 1, before, '소비 지수')
    after = _int(state['points_after'], 0, before, '시전 후 지수')
    if not _bool(state['isolated_spend_observed']) or spent != before or after != 0:
        raise ValueError('다른 지수 변화와 분리된 전체 소비 관측 필요')
    raw = state['raw_potential_operand']
    if raw is not None:
        raw = _int(raw, 0, 1000, '별도 원시 피연산자 관측')
    _, base, rate, stability, coefficient_id, stability_id, _ = module.SKILL_TERMS[sid]
    coefficient = base + rate*spent
    panel = _panel(state['panel'])
    _shape(state['effects'], _EFFECTS)
    if _number(state['effects']['fixed_damage'], '고정 피해') != 0:
        raise ValueError('별도 고정 피해 제외 필요')
    damage = damage_observation(state['damage'])
    models = {}
    with localcontext() as ctx:
        ctx.prec = 256
        for label, value in [('displayed_spend', coefficient), ('raw_operand', None if raw is None else (raw+1)*rate)]:
            if value is None:
                continue
            hit = _hit(panel, dict(target_defense=state['target_defense'], weakness_count=state['weakness_count'],
                                    cover_multiplier=state['cover_multiplier'], skill_multiplier=Decimal(value)/1000), state['effects'])
            actual = Fraction(damage['observed_damage_offered'])
            models[label] = dict(coefficient_permille=value, nominal_stability_damage=spent*stability if label=='displayed_spend' else raw+1,
                                 damage=hit, exact_signed_error=None if damage['critical_observed'] is None else str(actual-Fraction(hit['critical_hit' if damage['critical_observed'] else 'normal_hit'])))
    rows = ultimate_conversions(rank, state['conversions'], {target}, damage['observed_damage_offered'],
                                damage['hp_lost']+damage['shield_consumed'])
    return dict(skill_id=sid, provider_id=provider, target_id=target, distance=distance, spent_points=spent,
                coefficient_formula_id=coefficient_id, stability_formula_id=stability_id,
                raw_potential_operand=raw, models=models, damage_observation=damage, conversions=rows,
                nominal_other_ice_ally_gain=1 if rank>=2 else 0, runtime_operand_binding_confirmed=False,
                automatic_activation=False, team_ledger_integrated=False, damage_scoring=False)


def ultimate_conversions(rank, conversions, targets, offered, applied):
    """Compare explicit conversions for a hit or an isolated cast total."""
    if not isinstance(conversions, list) or len(conversions)>64 or (conversions and rank<4):
        raise ValueError('4돌 이상 결전기 피해 전환 관측만 지원')
    recipients, rows, initial = set(), [], None
    for item in conversions:
        _shape(item, ('recipient_id', 'shield_buff_id', 'initial_attack', 'before', 'after', 'isolated_conversion_observed')
               + (('enhancement_observation',) if isinstance(item,dict) and 'enhancement_observation' in item else ()))
        recipient = _int(item['recipient_id'], 1, 1000000, '보호막 수신자')
        buff = _int(item['shield_buff_id'], 1, 10**10, '혹한 보호막 ID')
        attack = Fraction(_number(item['initial_attack'], '제공자 기초 공격력'))
        if (recipient in recipients or recipient in targets or not _bool(item['isolated_conversion_observed'])
                or buff!=SHIELD_EFFECT_BY_RANK[rank][0] or (initial is not None and attack!=initial)
                or _number(item['after'], '이후 보호막') < _number(item['before'], '이전 보호막')):
            raise ValueError('동일 제공자의 분리된 수신자별 혹한 보호막 증가 관측 필요')
        initial = attack
        recipients.add(recipient)
        comparison = compare_damage_shield(rank, buff, 106504122, item['initial_attack'], item['before'], item['after'],
            offered, applied)
        if 'enhancement_observation' in item:
            comparison['enhancement_comparison'] = compare_shield_enhancements(comparison, item['enhancement_observation'])
        rows.append(dict(recipient_id=recipient, comparison=comparison))
    return rows
