"""Explicit final-state damage for reviewed observed attacks, separate from ranking."""
from decimal import Decimal, localcontext

from ..combat_formula_research import _number, research_damage_scenario
from .buff_damage import _project, ELEMENTS, ATTACK_TYPES
from .receipts import _shape
from .followup_state import state_fields
from .callback_effects import FIELD, validate_callback_effect_context
from .reference_scalars import REFERENCE_BASIS_FIELD, basis_rows, resolve_reference_scalars

CONTEXT_FIELDS = ('target_defense', 'weakness_count', 'cover_multiplier',
                  'crit_rate_percent', 'crit_damage_percent', 'damage_bonus_percent')


def observed_attack_damage(receipt, attack, context):
    """No buff projection: the caller supplies final, already resolved effects.

    The coefficient and scaling attack are taken from the validated receipt,
    never from the context. No extra fixed damage or owner stat inheritance.
    """
    _shape(context, CONTEXT_FIELDS)
    with localcontext() as ctx:
        ctx.prec = 256
        values = research_damage_scenario(final_attack=attack,
                    skill_multiplier=Decimal(receipt['raw_pow']) / 1000,
                    **context)
    return {k: values[k] for k in ('normal_hit', 'critical_hit', 'expected_damage',
                                    'critical_probability_used', 'model_status')}


def callback_context_fields(event):
    """Keep legacy final-state inputs distinct from opt-in pre-buff inputs."""
    fields = ('damage_context',) if 'damage_context' in event else ()
    if 'active_buff_context' in event:
        _shape(event['active_buff_context'], ('element', 'attack_type', 'confirmed_no_overlap'))
        options = event['active_buff_context']
        if (not fields or event['damage_context'] is None or options['confirmed_no_overlap'] is not True
                or options['element'] not in ELEMENTS or options['attack_type'] not in ATTACK_TYPES):
            raise ValueError('후속 공격 버프 적용 전 패널·속성·유형·중복 없음 확인 필요')
        fields += ('active_buff_context',)
    if REFERENCE_BASIS_FIELD in event:
        if 'active_buff_context' not in event:
            raise ValueError('후속 공격 참조 능력치는 버프 적용 전 문맥 필요')
        basis_rows(event[REFERENCE_BASIS_FIELD])
        fields += (REFERENCE_BASIS_FIELD,)
    if FIELD in event:
        validate_callback_effect_context(event)
        _shape(event['damage_context'], CONTEXT_FIELDS)
        fields += (FIELD,)
    return fields + state_fields(event)


def project_callback_damage(receipt, event, snapshot, effects=None, *, reference_seen=None):
    """Reuse the direct-hit reviewed scalar projection at the callback instant.

    Context is pre-selected-buff attack/crit/defense, not a final battle panel.
    Optional explicitly resolved gear and key receipts share the additive
    direct-hit model. No summon inheritance or new triggers are inferred.
    """
    callback_context_fields(event)
    options = event['active_buff_context']
    context = event['damage_context']
    _shape(context, CONTEXT_FIELDS)
    pending = dict(reference_seen or {})
    has_reference = REFERENCE_BASIS_FIELD in event
    if has_reference:
        snapshot = resolve_reference_scalars(snapshot, (event['unit_id'], event['target_id']),
                                             event[REFERENCE_BASIS_FIELD], pending)
    with localcontext() as ctx:
        ctx.prec = 256
        a, applied_a, excluded_a = _project(snapshot.get(event['unit_id']), role='attacker',
            element=options['element'], attack_type=options['attack_type'])
        b, applied_b, excluded_b = _project(snapshot.get(event['target_id']), role='target',
            element=options['element'], attack_type=options['attack_type'])
        if not has_reference and ('attack_flat' in a or 'defense_flat' in b):
            raise ValueError('후속 공격 정액 참조 능력치 투영 미지원')
        attack = _number(event['effective_attack'], '버프 적용 전 공격력')
        ignore = Decimal(0)
        if FIELD in event and effects is None:
            raise ValueError('후속 공격의 장비·키 효과 원장 필요')
        if effects is not None:
            active_ids = {r['buff_id'] for uid in (event['unit_id'],event['target_id'])
                          for r in snapshot.get(uid,{}).get('active_buffs',[])}
            key = effects['key_receipt']
            if key is not None and active_ids & {r['buff_id'] for r in key['key_effects']['effects'] if r['active'] and r['included_in_hit']}:
                raise ValueError('후속 공격의 키와 활성 버프 중복 합산 미지원')
            for ch, value in effects['applied_effects'].items():
                a[ch] = a.get(ch,Decimal(0))+value
            ignore = effects['defense_ignore_percent']
        flat_attack = a.get('attack_flat', Decimal(0))
        flat_defense = b.get('defense_flat', Decimal(0))
        effective_attack = attack * (1 + a.get('attack_buff_percent', Decimal(0))/100) + flat_attack
        projected = dict(context,
            target_defense=(_number(context['target_defense'], '버프 적용 전 방어력') * (1 + b.get('defense_percent', Decimal(0))/100) + flat_defense) * (1-ignore/100),
            crit_rate_percent=_number(context['crit_rate_percent'], '버프 적용 전 치명률') + a.get('crit_rate_bonus_pp', Decimal(0)),
            crit_damage_percent=_number(context['crit_damage_percent'], '버프 적용 전 치명 피해') + a.get('crit_damage_bonus_pp', Decimal(0)),
            damage_bonus_percent=_number(context['damage_bonus_percent'], '기타 피해 증감') + a.get('damage_bonus_percent', Decimal(0)) + b.get('damage_bonus_percent', Decimal(0)))
        before = observed_attack_damage(receipt, attack, context)
        after = observed_attack_damage(receipt, effective_attack, projected)
        result = dict(modeled_damage=after, buff_projection=dict(
            pre_buff_attack=attack, effective_attack=effective_attack,
            pre_buff_damage=before, projected_context=projected,
            effective_nominal_attack_component=effective_attack * Decimal(receipt['raw_pow'])/1000,
            applied_scalars=applied_a+applied_b, excluded_scalars=excluded_a+excluded_b,
            active_buff_ids_by_role={role:[r['buff_id'] for r in snapshot.get(uid, {}).get('active_buffs', [])]
                for role,uid in (('attacker',event['unit_id']),('target',event['target_id']))},
            nominal_component_basis='pre_buff_attack', element=options['element'], attack_type=options['attack_type']))
        if effects is not None:
            result['callback_effect_receipt'] = effects
        if has_reference:
            result['buff_projection'].update(reference_attack_flat=flat_attack, reference_defense_flat=flat_defense,
                reference_model='assume_flat_after_percent_single_observed_stack')
            if reference_seen is not None:
                reference_seen.update(pending)
        return result


def observed_damage_summary(summon_attacks, callback_attacks, direct_after):
    """Summarize only explicitly modeled observations; missing is not zero."""
    rows = sorted([*summon_attacks, *callback_attacks], key=lambda r: r['occurrence'])
    modeled = [r for r in rows if 'modeled_damage' in r]
    missing = [r['occurrence'] for r in rows if 'modeled_damage' not in r]
    per_unit = {}
    with localcontext() as ctx:
        ctx.prec = 256
        total = sum((r['modeled_damage']['expected_damage'] for r in modeled), Decimal(0))
        for row in modeled:
            unit = row['unit_id']
            per_unit[unit] = per_unit.get(unit, Decimal(0)) + row['modeled_damage']['expected_damage']
        combined = direct_after + total if rows and not missing else None
    return dict(observed_attack_damage_summary=dict(
        observed_count=len(rows), modeled_count=len(modeled),
        missing_damage_context_occurrences=missing,
        modeled_expected_subtotal=total if modeled else None,
        modeled_expected_by_owner=per_unit,
        direct_after_plus_all_observed_modeled=combined,
        ranking_included=False,
        scope='Explicit final-state or opt-in reviewed active buff projection for callbacks; not full battle damage or optimizer score.'))


def predicted_status_damage_summary(predictions):
    """Never label a forecast as an observed attack or include it in observed totals."""
    if not predictions:
        return None
    modeled = [r for r in predictions if 'modeled_damage' in r]
    with localcontext() as ctx:
        ctx.prec = 256
        total = sum((r['modeled_damage']['expected_damage'] for r in modeled), Decimal(0))
    return dict(predicted_count=len(predictions), modeled_count=len(modeled),
                missing_damage_context_occurrences=[r['occurrence'] for r in predictions if 'modeled_damage' not in r],
                modeled_expected_subtotal=total if modeled else None,
                complete_expected_subtotal=total if len(modeled)==len(predictions) else None,
                ranking_included=False, actual_activation_confirmed=False)
