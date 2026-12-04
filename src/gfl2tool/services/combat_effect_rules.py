"""Revision-pinned, description/table-crosschecked combat effect subset.

No game files are read here. Context is supplied explicitly for each hit;
this is not a game-runtime interpreter or a proof of stacking semantics.
The reviewed rules represent the displayed effects, not every internal side
 effect of the buffs. HP uses an explicit permille state, not a guessed ratio
rounding policy.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil
from .combat_scenarios import compare_combat_scenarios, MAX_GROUPS, _panel
from .combat_formula_research import _number
from .combat_effect_extended import STATE_FIELDS as EXTENDED_STATE_FIELDS, extended_rules, predicate_state_key
from .combat_effect_stateful import STATE_FIELDS as STATEFUL_FIELDS, stateful_rules

from .combat_effect_advanced import STATE_FIELDS as ADVANCED_FIELDS, advanced_rules

from .combat_effect_tactical import STATE_FIELDS as TACTICAL_FIELDS, tactical_rules

from .combat_effect_prepared import STATE_FIELDS as PREPARED_FIELDS, prepared_rules

STATE_FIELDS = {**EXTENDED_STATE_FIELDS, **STATEFUL_FIELDS, **ADVANCED_FIELDS, **TACTICAL_FIELDS, **PREPARED_FIELDS}

REVISION = '1216453'
# Fingerprint of the approved reference used for the ID mapping.
REFERENCE_SHA256 = '9ade73e743e74185d8de9fa71124e2a30235b18060c4dde0d309630d4d0aa3f2'
ELEMENTS = ('physical', 'fire', 'electric', 'ice', 'acid', 'water')
# (channel, units in tenths of a percentage point, predicates)
# Separate channels are retained until the caller opts into an additive model.
_RULES = {}
for stage in range(1, 7):
    minimum = 1000 if stage == 1 else 1101 - 100*stage
    amount = 150 + 30*(stage-1)
    _RULES[5100010+stage] = (('hit_damage', amount, (('hp_min', minimum),)),
                             ('release_heal', amount, (('hp_min', minimum),)))
    _RULES[5103420+stage] = (('outround_dam', 100+20*(stage-1), (('hp_min', 801), ('out_of_turn', True))),)
    for base, channel, predicate in ((5107620, 'aoe_dam', (('damage_kind','area'),)),
                                     (5108120, 'element_add_ice', (('element','ice'),)),
                                     (5108320, 'aoe_dam', (('damage_kind','area'),))):
        _RULES[base+stage] = ((channel, 100+20*(stage-1), predicate),)
    for base, channel, sign in ((5110080, 'release_heal', 1), (5110090, 'hit_damage', 1),
                                (5110100, 'behit_damage', -1)):
        _RULES[base+stage] = ((channel, sign*10*stage, ()),)
    for base, channel, predicate in ((5104920,'element_add_poison',(('out_of_turn',True),('element','acid'))),
                                     (5105320,'hit_damage',(('hp_below',750),)),
                                     (5106320,'hit_damage',(('hp_min',1000),)),
                                     (5106520,'hit_damage',(('shielded',True),)),
                                     (5106820,'hit_damage',(('out_of_turn',True),('element','fire')))):
        _RULES[base+stage] = ((channel,100+20*(stage-1),predicate),)
    _RULES[5107320+stage] = (('element_add_electric',50+10*(stage-1),(('element','electric'),)),
                             ('hit_damage',50+10*(stage-1),(('melee',True),)))
_SET_IDS = {1010,1011,1012,1013,1014,1015,1017,1018,1019}
for sid, element in zip(range(1010,1016), ('physical','fire','ice','acid','electric','water'), strict=True):
    _RULES[sid] = (('hit_damage', 200, (('element', element),)),)
_RULES[1017] = (('hit_damage', 250, (('out_of_turn', True),)),)
_RULES[1018] = (('behit_damage', -150, (('shielded', True),)),
                ('accept_heal', 150, (('shielded', True),)))
_RULES[1019] = (('hit_damage', 120, ()), ('hit_damage', 240, (('melee', True),)))
_EXTRA_RULES, _SCALES = extended_rules()
_RULES.update(_EXTRA_RULES)
_SET_IDS.update((1002,1003))
_STATEFUL_RULES, _STATEFUL_SCALES = stateful_rules()
_RULES.update(_STATEFUL_RULES)
_SCALES.update(_STATEFUL_SCALES)
_SET_IDS.update((1001,1004,1020))
_ADVANCED_RULES, _ADVANCED_SCALES, _DIVISORS = advanced_rules()
_RULES.update(_ADVANCED_RULES)
_SCALES.update(_ADVANCED_SCALES)
_SET_IDS.add(1006)
_TACTICAL_RULES, _TACTICAL_SCALES = tactical_rules()
_RULES.update(_TACTICAL_RULES)
_SCALES.update(_TACTICAL_SCALES)
_PREPARED_RULES, _PREPARED_SCALES = prepared_rules()
_RULES.update(_PREPARED_RULES)
_SCALES.update(_PREPARED_SCALES)
_SET_IDS.add(1005)
_DAMAGE_CHANNELS = {'hit_damage', 'outround_dam', 'aoe_dam', 'element_add_ice', 'element_add_poison', 'element_add_electric', 'target_damage_taken'}
_STATE_KEYS = {'hp_permille','out_of_turn','damage_kind','element','shielded','melee'}


def supported_effect_rules():
    """Detached description of the supported scope; not a raw game table."""
    return {sid: {'kind':'set' if sid in _SET_IDS else 'weapon',
                  'effects':[dict(channel=c,units=n,predicates=dict(p), **({'unit_kind':'points'} if c=='stability_recovery_points' else {}), **({'scale':_SCALES[(sid,i)]} if (sid,i) in _SCALES else {}), **({'divisor':_DIVISORS[(sid,i)]} if (sid,i) in _DIVISORS else {})) for i,(c,n,p) in enumerate(rows)]}
            for sid,rows in _RULES.items()}


def _validate_ids(weapon_skill_id, set_skill_id):
    for kind, sid in (('weapon',weapon_skill_id), ('set',set_skill_id)):
        if type(sid) is not int or sid < 0:
            raise ValueError('미확인 스킬 ID')
        if sid and (sid not in _RULES or (sid in _SET_IDS) != (kind == 'set')):
            raise ValueError(f'아직 해석하지 않은 {kind} 스킬: {sid}')


def required_effect_state_fields(weapon_skill_id, set_skill_id):
    """Only extra inputs needed for selected rules; never assume zero/false."""
    _validate_ids(weapon_skill_id,set_skill_id)
    keys = set()
    for sid in (weapon_skill_id,set_skill_id):
        for i, (_,_,predicates) in enumerate(_RULES.get(sid,())):
            keys.update(k for p,_ in predicates if (k:=predicate_state_key(p)) in STATE_FIELDS)
            for p,_ in predicates:
                if p in ('target_full_or_lower_hp','target_hp_lower'):
                    keys.add('target_hp_permille')
                elif p == 'target_stability_extreme':
                    keys.add('target_stability_permille')
            if (sid,i) in _SCALES:
                keys.add(_SCALES[(sid,i)][0])
    return {k:v for k,v in STATE_FIELDS.items() if k in keys}


def _active(state,k,v):
    if k == 'hp_below':
        return state['hp_permille'] < v
    if k == 'hp_min':
        return state['hp_permille'] >= v
    if k == 'target_hp_lower':
        return (state['target_hp_permille']<state['hp_permille']) == v
    if k == 'target_full_or_lower_hp':
        return (state['target_hp_permille']==1000 or state['target_hp_permille']<state['hp_permille']) == v
    if k == 'target_stability_extreme':
        return (state['target_stability_permille'] in (0,1000)) == v
    if k == 'nonphysical_element':
        return (state['element']!='physical') == v
    if k == 'electric_or_melee':
        return (state['element']=='electric' or state['melee']) == v
    if k.endswith('_min'):
        return state[k[:-4]] >= v
    if k.endswith('_max'):
        return state[k[:-4]] <= v
    return state[k] == v


def resolve_combat_effects(*, revision, weapon_skill_id, set_skill_id, state):
    """Explicit pre-hit state for the equipped doll's own hit only.

    ID 0 denotes confirmed absence; null/unknown IDs are not silently zero.
    A selected set is a caller assertion. Extra stack/count state is required
    even when a predicate is false, so no missing effect can be hidden.
    """
    if revision != REVISION:
        raise ValueError('전투 효과 참조 리비전 불일치')
    required = required_effect_state_fields(weapon_skill_id,set_skill_id)
    if not isinstance(state, dict) or not _STATE_KEYS <= set(state) or set(state)-(_STATE_KEYS|STATE_FIELDS.keys()):
        raise ValueError('전투 상태 입력 누락 또는 알 수 없는 항목')
    if (type(state['hp_permille']) is not int or not 0 <= state['hp_permille'] <= 1000
            or any(type(state[k]) is not bool for k in ('out_of_turn','shielded','melee'))
            or state['damage_kind'] not in ('single','area') or state['element'] not in ELEMENTS):
        raise ValueError('전투 상태 범위 오류')
    if required.keys()-state.keys():
        raise ValueError('추가 전투 상태 입력 필요: '+', '.join(required[k][0] for k in required if k not in state))
    for k,(label,lo,hi) in STATE_FIELDS.items():
        if k not in state:
            continue
        value=state[k]
        if (type(value) is not bool if lo is None else type(value) is not int or not lo<=value<=hi):
            raise ValueError(f'{label}: 전투 상태 범위 오류')
    if any(state.get(k) for k in ('self_fire_buff','self_electric_buff','self_water_buff')) and state.get('self_buff') is False:
        raise ValueError('속성계 버프 보유와 전체 버프 상태가 모순됩니다.')
    if state.get('target_debuff_count') == 0 and any(state.get(key) for key in ('target_electric_debuff','target_fire_debuff','target_acid_debuff','target_ice_debuff','target_water_debuff','target_element_debuff','target_defense_debuff','target_movement_debuff')):
        raise ValueError('대상 디버프 수와 개별 디버프 상태가 모순됩니다.')
    if state.get('emergency_recovery_triggered') and state.get('active_heal') is False:
        raise ValueError('응급 회복은 액티브 치료에만 발동합니다.')
    if state.get('normal_attack') and (state.get('active_skill') or state.get('ultimate_hit')):
        raise ValueError('일반 공격과 액티브 스킬 상태가 모순됩니다.')
    if state.get('ultimate_hit') and state.get('active_skill') is False:
        raise ValueError('결전기와 액티브 스킬 상태가 모순됩니다.')
    result = []
    for kind, sid in (('weapon',weapon_skill_id), ('set',set_skill_id)):
        for i,(channel, units, predicates) in enumerate(_RULES.get(sid,())):
            scale=_SCALES.get((sid,i))
            count=min(state[scale[0]]//_DIVISORS.get((sid,i),1),scale[1]) if scale else 1
            active = count>0 and all(_active(state,k,v) for k,v in predicates)
            result.append({'kind':kind,'skill_id':sid,'channel':channel,'active':active,
                           **({'points':units*count} if channel=='stability_recovery_points' else {'percent':Decimal(units*count)/10}),
                           'predicates':dict(predicates),
                           **({'stack_count':count,'stack_cap':scale[1]} if scale else {})})
    return result


def compare_effect_scenarios(*, revision, stacking_model, before, after, hits):
    """Apply supported effects under a caller-selected ADDITIVE hypothesis.

    `before`/`after` are panel dicts as in combat-scenario. Each hit adds two
    effect contexts. Manual damage bonuses must exclude these same effects.
    Healing and received damage are reported separately, never added to hits.
    No changes to account data, recommendations or plan persistence.
    """
    if stacking_model != 'assume_additive':
        raise ValueError('피해 증가 합연산 가정을 명시해야 합니다.')
    if not isinstance(hits, list) or not 1 <= len(hits) <= MAX_GROUPS:
        raise ValueError('타격 그룹은 1~64개여야 합니다.')
    before, after = _panel(before), _panel(after)
    prepared, trace = [], []
    for hit in hits:
        if not isinstance(hit, dict) or not {'before_context','after_context'} <= set(hit):
            raise ValueError('타격별 효과 상태 필요')
        row = {k:v for k,v in hit.items() if k not in ('before_context','after_context')}
        entry = {}
        contexts = [hit[k+'_context'] for k in ('before','after')]
        has_keys = [isinstance(c,dict) and 'key_ids' in c for c in contexts]
        if any(has_keys):
            from .combat_key_effects import validate_key_comparison
            if not all(has_keys):
                raise ValueError('추천 전후 키 효과 범위 일치 필요')
            validate_key_comparison(contexts[0]['key_ids'], contexts[1]['key_ids'])
        for side in ('before','after'):
            context = hit[side+'_context']
            base_fields = {'weapon_skill_id','set_skill_id','state'}
            expected = base_fields | ({'key_ids','key_confirmations'} if any(has_keys) else set())
            if not isinstance(context, dict) or set(context) != expected:
                raise ValueError('장비 효과 상태 형식 오류')
            effects = resolve_combat_effects(revision=revision, **{k:context[k] for k in base_fields})
            key_result = None
            if any(has_keys):
                from .combat_key_effects import resolve_key_effects
                key_result = resolve_key_effects(revision=revision, key_ids=context['key_ids'],
                                                 confirmations=context['key_confirmations'], hit_state=context['state'])
                effects.extend(r for r in key_result['effects'] if r['included_in_hit'])
            if not isinstance(row.get(side), dict) or 'damage_bonus_percent' not in row[side]:
                raise ValueError('기타 피해 증감 입력 필요')
            if 'hit_weakness_count' in context['state'] and context['state']['hit_weakness_count'] != row[side].get('weakness_count',row.get('weakness_count')):
                raise ValueError('효과 상태와 타격 약점 수 불일치')
            bonus = sum((r['percent'] for r in effects if r['active'] and r['channel'] in _DAMAGE_CHANNELS), Decimal(0))
            crit = sum((r['percent'] for r in effects if r['active'] and r['channel']=='crit_mult'), Decimal(0))
            rate = sum((r['percent'] for r in effects if r['active'] and r['channel']=='crit_rate'), Decimal(0))
            attack = sum((r['percent'] for r in effects if r['active'] and r['channel']=='attack_buff'), Decimal(0))
            fixed_rates = [r['percent'] for r in effects if r['active'] and r['channel']=='fixed_damage_atk']
            ignore = sum((r['percent'] for r in effects if r['active'] and r['channel']=='defense_ignore'), Decimal(0))
            with localcontext() as ctx:
                ctx.prec = 256
                manual = _number(row[side]['damage_bonus_percent'], '기타 피해 증감')
                row[side] = dict(row[side], damage_bonus_percent=manual+bonus)
                if 'crit_damage_bonus_pp' not in row[side]:
                    raise ValueError('기타 치명 피해 증감 입력 필요')
                row[side]['crit_damage_bonus_pp'] = _number(row[side]['crit_damage_bonus_pp'],'기타 치명 피해')+crit
                for field, extra in (('crit_rate_bonus_pp',rate),('attack_buff_percent',attack)):
                    if field not in row[side]:
                        raise ValueError('기타 전투 능력치 증감 입력 필요')
                    row[side][field] = _number(row[side][field],field)+extra
                fixed = 0
                if fixed_rates:
                    stats = before if side=='before' else after
                    final_attack = Fraction(stats['attack']) * (1+Fraction(row[side]['attack_buff_percent'])/100)
                    manual_fixed = _number(row[side].get('fixed_damage'),'기타 고정 피해')
                    if final_attack<=0 or manual_fixed<0:
                        raise ValueError('고정 피해 계산 능력치 범위 오류')
                    fixed = sum(ceil(final_attack*Fraction(rate)/100) for rate in fixed_rates)
                    row[side]['fixed_damage'] = manual_fixed+fixed
                if ignore:
                    if ignore > 100:
                        raise ValueError('방어력 무시 합계가 100%를 초과합니다. 중첩 규칙 미확인')
                    defense = _number(row[side].get('target_defense',row.get('target_defense')), '효과 적용 전 유효 방어력')
                    row[side]['target_defense'] = defense*(1-ignore/100)
            entry[side] = {'effects':effects,'assumed_additive_damage_percent':bonus,'assumed_crit_damage_bonus_pp':crit,'assumed_defense_ignore_percent':ignore,'assumed_crit_rate_bonus_pp':rate,'assumed_attack_buff_percent':attack,'assumed_fixed_damage':fixed}
            if key_result is not None:
                entry[side]['key_effects'] = key_result
        trace.append(entry)
        prepared.append(row)
    output = compare_combat_scenarios(before, after, prepared)
    return dict(output, effect_trace=trace, stacking_model=stacking_model, revision=revision,
                scope='reviewed weapon/set and optional confirmed key subset and explicit hit conditions; caller-confirmed fixed procs; own hit only; no ally/summon propagation, stack transitions, other skills, remolding, turn order or DPS',
                effect_scope='reviewed subset; explicit context; explicit stack state; no trigger ordering, ally/summon propagation, other skills, or game validation')
