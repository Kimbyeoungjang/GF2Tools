"""Per-hit observed chain projection; a known first critical selects a branch, not a trigger."""
from decimal import Decimal, localcontext
from ..combat_formula_research import _number
from .receipts import _shape, _int, _bool
from .observed_attack_damage import observed_attack_damage, CONTEXT_FIELDS
from .sentinel_makiatto import SKILL_CRITICAL_CHAINS, direct_effects, compare_chain_stack


def selected_chain_ids(allowed, keys):
    """Only the selected rank and key route is eligible for a cast."""
    return {sid + (10 if 203401 in keys else 0) for sid in SKILL_CRITICAL_CHAINS if sid in allowed}


def chain_hit(e, rank, allowed, keys, prior_ambush, owner, turn, first=None, *, alva_proof=None):
    second = e['event'] == 'chain_second_hit'
    _shape(e, ('event', 'occurrence', 'unit_id', 'target_id', 'skill_id', 'effective_attack',
               'damage_context', 'direct_effects', 'occupancy_occurrence', 'hit_observed',
               'critical_observed', 'hp_lost', 'shield_consumed', 'target_hp_after')
           + (('first_hit',) if second else ()))
    n = e['occurrence']
    sid = _int(e['skill_id'], 1, 10**10, '한파 스킬')
    target = _int(e['target_id'], 1, 1000000, '대상')
    if (_int(e['unit_id'], 1, 1000000, '인형') != owner or sid not in selected_chain_ids(allowed, keys)):
        raise ValueError('현재 돌파 및 고유키의 한파와 동일 인형 필요')
    variant = 203401 in keys
    base = sid-10 if variant else sid
    raw1, raw2, bonus, rate, critical_bonus, source = SKILL_CRITICAL_CHAINS[base]
    if second and (not raw2 or first is None or first['occurrence'] != _int(e['first_hit'], 1, n-1, '첫 타격')
                   or first['skill_id'] != sid or first['target_id'] != target or first['target_hp_after'] == 0):
        raise ValueError('동일 생존 대상의 대기 중인 한파 첫 타격 필요')
    observed = _bool(e['hit_observed'])
    critical = e['critical_observed']
    if critical is not None:
        _bool(critical)
    hp = _int(e['hp_lost'], 0, 10**12, '체력 손실')
    shield = _int(e['shield_consumed'], 0, 10**12, '보호막 손실')
    hp_after = _int(e['target_hp_after'], 0, 10**12, '대상 잔여 체력')
    if not observed and (hp or shield or critical is True):
        raise ValueError('명중 실패와 피해/치명 관측 불일치')
    context = e['damage_context']
    _shape(context, CONTEXT_FIELDS)
    spec = e['direct_effects']
    if not isinstance(spec, dict) or 'chain_stacks_after' not in spec:
        raise ValueError('타격 후 한파 스택 관측 필요')
    proof = direct_effects(spec, rank, dict(selection=dict(rank=rank, skill_id=base), element='ice',
        attack_type='single', attacker_id=owner, target_id=target, weakness_count=context['weakness_count']),
        keys, prior_ambush, n, turn)
    if second and first['proof']['observed_chain_stacks_after'] != proof['chain_attack_stacks']:
        raise ValueError('한파 첫 타격 후 스택과 두 번째 타격 전 스택 불일치')
    raw = raw2 if second else raw1
    attack = _number(e['effective_attack'], '적용 전 공격력')
    with localcontext() as ctx:
        ctx.prec = 256
        revised = dict(context,
            target_defense=_number(context['target_defense'], '방어력')*(1000-proof['defense_ignore_permille'])/1000,
            crit_rate_percent=_number(context['crit_rate_percent'], '치명률')+Decimal(proof['crit_rate_bonus_permille'])/10,
            crit_damage_percent=_number(context['crit_damage_percent'], '치명피해')+Decimal(proof['crit_damage_bonus_permille'])/10,
            damage_bonus_percent=_number(context['damage_bonus_percent'], '피해 증감')+Decimal(proof['damage_bonus_permille'])/10)
        projected_attack = attack*(1000+proof['attack_bonus_permille'])/1000
        def calculate(rb=0, cb=0, *, support=None):
            extra_damage = Decimal(0) if support is None else Decimal(support['damage_bonus_permille'])/10
            extra_crit = Decimal(0) if support is None else Decimal(support['crit_damage_bonus_permille'])/10
            return observed_attack_damage(dict(raw_pow=raw), projected_attack, dict(revised,
                target_defense=revised['target_defense']*(1000-(support or {}).get('leap_defense',{}).get('defense_ignore_permille',0))/1000,
                crit_rate_percent=revised['crit_rate_percent']+Decimal(rb)/10,
                crit_damage_percent=revised['crit_damage_percent']+Decimal(cb)/10+extra_crit,
                damage_bonus_percent=revised['damage_bonus_percent']+extra_damage))
        branches = None
        if second:
            branches = dict(if_first_normal=calculate(), if_first_critical=calculate(rate, critical_bonus))
            first_critical = first['critical_observed']
            selected = ('if_first_critical' if first_critical else 'if_first_normal') if first_critical is not None else None
            damage = branches[selected] if selected is not None else None
        else:
            selected = None
            damage = calculate(cb=bonus)
        # HP/shield loss may be capped by target state; it is not offered damage.
        nominal = None if damage is None or not observed or critical is None else damage['critical_hit' if critical else 'normal_hit']
        projection = None
        if alva_proof is not None:
            supported_branches = None
            if second:
                supported_branches = dict(if_first_normal=calculate(support=alva_proof),
                    if_first_critical=calculate(rate, critical_bonus, support=alva_proof))
                supported_damage = supported_branches[selected] if selected is not None else None
            else:
                supported_damage = calculate(cb=bonus, support=alva_proof)
            projection = dict(alva_proof, before=damage, after=supported_damage,
                before_branches=branches, after_branches=supported_branches, selected_branch=selected,
                nominal_damage_for_observed_critical=None if supported_damage is None or not observed or critical is None
                    else supported_damage['critical_hit' if critical else 'normal_hit'])
    # Retain contradictions rather than silently changing the observed outcome.
    probability_conflict = None if damage is None or not observed or critical is None else (
        (damage['critical_probability_used'] == 1 and not critical)
        or (damage['critical_probability_used'] == 0 and critical))
    stack = compare_chain_stack(proof, dict(trigger_hit=n, observed_hp_lost=hp, observed_shield_consumed=shield))
    result = dict(occurrence=n, skill_id=sid, raw_skill_id=(103405121 if variant else 103405021) if second else sid,
                base_skill_id=base, key_variant=variant, target_id=target,
                target_hp_after=hp_after, hit_observed=observed, critical_observed=critical, proof=proof,
                coefficient_permille=raw, source_buff_id=source, second_component_defined=bool(raw2),
                first_hit=first['occurrence'] if second else None, projected_attack=projected_attack,
                damage=damage, conditional_branches=branches, selected_branch=selected,
                nominal_damage_for_observed_critical=nominal, critical_probability_conflict=probability_conflict, observed_hp_lost=hp, observed_shield_consumed=shield,
                chain_stack_comparison=stack, automatic_activation=False, damage_scoring=False)
    if projection is not None:
        result['alva_ally_ice_projection'] = projection
    return result
