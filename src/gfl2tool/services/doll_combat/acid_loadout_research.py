"""Opt-in bridge to reviewed loadout rules; no inventory or trigger inference."""
from fractions import Fraction

from ..combat_effect_rules import REVISION, resolve_combat_effects
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import resolve_key_effects
from ..combat_remolding_effects import required_plan_remolding_fields, resolve_plan_remolding
from .receipts import _shape

# Distinct scalar groups are a hypothesis, not verified game stack groups.
LOADOUT_SCALARS = ('outround_dam', 'aoe_dam', 'single_dam', 'element_add_physics', 'equipment_target_damage_taken')
_ELEMENT_SCALARS = {'element_add_physics': 'physical', 'element_add_poison': 'acid',
                    'element_add_ice': 'ice', 'element_add_fire': 'fire',
                    'element_add_electric': 'electric', 'element_add_water': 'water'}


# FeaturesEntryData -> BattleSkillData -> BattleBuffData; see offline audit.
# Value: skill ID base, child-buff flag, literal source scalar.
_REMOLDING_SOURCE = {
    12002: (40030060, True, 'crit_mult'), 12003: (40030070, True, 'crit_mult'),
    12004: (40030080, True, 'crit_mult'), 14002: (40030020, True, 'hit_damage'),
    14003: (40030030, False, 'single_dam'), 14004: (40030040, False, 'aoe_dam'),
    **{22000+i: (40032000+10*i, True, 'crit_mult') for i in range(1, 9)},
    22010: (40032100, True, 'hit_damage'),
    **{24000+i: (40031000+10*i, False, 'element_add_'+suffix) for i, suffix in
       enumerate(('fire', 'ice', 'poison', 'water', 'electric', 'physics'), 1)},
    24007: (40031070, True, 'hit_damage'), 24008: (40031080, False, 'outround_dam'),
    24009: (40031090, True, 'hit_damage'), 24010: (40031100, True, 'hit_damage'),
}


def remolding_source(option_id):
    """Literal reviewed skill/buff mapping, not an execution rule."""
    group, level = divmod(option_id, 100)
    base, child, scalar = _REMOLDING_SOURCE[group]
    skill = base + level
    return skill, skill*10+1 if child else skill, scalar


def resolve_acid_loadout_terms(context, hit, occupied_buff_ids):
    """Return reviewed damage-only terms and explicit exclusion evidence."""
    _shape(context, ('confirmed_no_overlap', 'weapon_skill_id', 'set_skill_id', 'state',
                     'common_key_ids', 'key_confirmations', 'effective_remolding_ids'))
    if context['confirmed_no_overlap'] is not True:
        raise ValueError('장비/키/리몰딩과 기준 수치 및 활성 버프의 중복 배제 확인 필요')
    observed = hit['acid_element_context']
    element = {0: 'physical', 4: 'acid'}[observed['observed_element_id']]
    state = context['state']
    if not isinstance(state, dict):
        raise ValueError('장비 관측 상태 필요')
    fixed = dict(element=element, hit_weakness_count=observed['observed_weakness_count'],
                 target_stability_broken=observed['observed_broken_before'])
    for name, value in fixed.items():
        if name in state and (type(state[name]) is not type(value) or state[name] != value):
            raise ValueError('장비 상태와 타격 관측 불일치: ' + name)
    state = dict(state, **fixed)
    remolding_only = required_plan_remolding_fields(context['effective_remolding_ids']) & {'target_boss'}
    equipment = resolve_combat_effects(revision=REVISION, weapon_skill_id=context['weapon_skill_id'],
                                       set_skill_id=context['set_skill_id'],
                                       state={k: v for k, v in state.items() if k not in remolding_only})
    ids = context['common_key_ids']
    if type(ids) is not list or any(type(i) is not int or KEY_CATALOG.get(i, (0,))[0] != 2 for i in ids):
        raise ValueError('공용키 ID만 별도 입력 가능')
    keys = resolve_key_effects(revision=REVISION, key_ids=ids, confirmations=context['key_confirmations'], hit_state=state)
    remolding = resolve_plan_remolding(revision=REVISION, stacking_model='assume_additive',
                                      ids=context['effective_remolding_ids'], state=state)
    terms, excluded, unresolved = [], [], []
    occupied = set(occupied_buff_ids)
    for i, r in enumerate(equipment):
        entry = dict(origin=r['kind'], skill_id=r['skill_id'], rule_index=i,
                     source_unit_id=hit['unit_id'], scalar=r['channel'])
        _append(entry, r, element, terms, excluded)
    for r in keys['effects']:
        bid = r['buff_id']
        if bid in occupied:
            raise ValueError('이미 관측 원장에 존재하는 키 버프 중복: ' + str(bid))
        # Source property, not normalized legacy channel: e.g. ice resistance
        # reduction is NOT generic target damage taken.
        scalar = r['source_property']
        if r['key_id'] == 901035 and r['active'] and not fixed['target_stability_broken']:
            raise ValueError('안정 붕괴 공용키와 타격 직전 상태 불일치')
        entry = dict(origin='common_key', key_id=r['key_id'], buff_id=bid,
                     source_unit_id=hit['unit_id'], scalar=scalar, source_channel=r['channel'])
        if not r['included_in_hit']:
            excluded.append(dict(entry, reason='non_direct_key_effect', active=r['active']))
        else:
            _append(entry, r, element, terms, excluded)
    for r in remolding['effects']:
        skill, bid, scalar = remolding_source(r['option_id'])
        if bid in occupied:
            raise ValueError('이미 관측 원장에 존재하는 리몰딩 버프 중복: ' + str(bid))
        entry = dict(origin='remolding', option_id=r['option_id'], skill_id=skill, buff_id=bid,
                     source_unit_id=hit['unit_id'], scalar=scalar, source_channel=r['channel'])
        _append(entry, r, element, terms, excluded)
    for kid in keys['unmodeled_key_ids']:
        # Pure panel keys have no battle skill; their contribution is already
        # in the effective final operands. Other partial/unknown effects block.
        if KEY_CATALOG[kid][1] != 0:
            unresolved.append(dict(kind='common_key', id=kid, reason='partial_or_unmodeled_combat_key'))
        else:
            excluded.append(dict(origin='common_key', key_id=kid, reason='panel_only_key'))
    for oid in remolding['unmodeled_option_ids']:
        unresolved.append(dict(kind='remolding', id=oid, reason='unmodeled_remolding_option'))
    return dict(terms=terms, excluded=excluded, unresolved=unresolved, confirmed_no_overlap=True,
                full_loadout_confirmed=False, automatic_trigger=False)


def _append(entry, row, element, terms, excluded):
    scalar = entry['scalar']
    if 'percent' in row:
        value = Fraction(row['percent']) * 10
        if value.denominator != 1:
            raise ValueError('장비 원본 계수 단위 오류')
        entry = dict(entry, raw_permille=int(value))
    if not row['active']:
        excluded.append(dict(entry, reason='inactive_observed_condition'))
    elif scalar in _ELEMENT_SCALARS and _ELEMENT_SCALARS[scalar] != element:
        excluded.append(dict(entry, reason='different_element'))
    elif scalar == 'behit_damage' and entry['origin'] != 'common_key':
        # Own incoming damage is not enemy vulnerability.
        excluded.append(dict(entry, reason='own_received_damage_not_target'))
    elif scalar in ('hit_damage', 'element_add_poison', 'behit_damage', *LOADOUT_SCALARS):
        terms.append(entry)
    elif scalar == 'target_damage_taken' and entry['origin'] in ('weapon', 'set'):
        terms.append(dict(entry, scalar='equipment_target_damage_taken', source_scalar=scalar))
    else:
        excluded.append(dict(entry, reason='not_reviewed_damage_scalar'))
