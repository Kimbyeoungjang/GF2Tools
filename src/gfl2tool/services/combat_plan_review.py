"""Read-only whole-plan comparison across caller-specified battle conditions.

A joint equipment plan is indivisible: never combine individually preferred
members from different plans. Only the reviewed own-hit hypothesis is tested;
this is not an optimizer, a game validation or permission to save a plan.
"""
from copy import deepcopy
from decimal import Decimal, localcontext
from .combat_effect_rules import REVISION, compare_effect_scenarios, required_effect_state_fields
from .combat_scenarios import _panel, MAX_GROUPS
from .combat_formula_research import _number
from .combat_remolding_effects import plan_remolding_ids, required_plan_remolding_fields, resolve_plan_remolding
from .combat_key_effects import key_confirmation_template, validate_key_comparison, unmodeled_key_ids
from .combat_phenomenon_effects import supported_phenomenon_hit_rules, required_phenomenon_fields, resolve_phenomenon_hit

MAX_SCENARIOS = 16
MAX_MEMBERS = 12
SCHEMA = 'gf2-combat-plan-review-1'


def remolding_for_side(member, side):
    if 'remolding_ids' in member:
        return member['remolding_ids'][side]
    return member.get('current_remolding_ids')


def phenomenon_for_side(member, side):
    return member.get('phenomenon_ids', {}).get(side)


def _members(members):
    if not isinstance(members, dict) or not 1 <= len(members) <= MAX_MEMBERS:
        raise ValueError('제대 비교 인형 수 범위 오류')
    modes = set()
    phenomenon_modes = set()
    key_modes = set()
    direct = supported_phenomenon_hit_rules()
    for pos, row in members.items():
        if not isinstance(pos,str) or not pos.isdecimal() or not 1 <= int(pos) <= MAX_MEMBERS or str(int(pos)) != pos:
            raise ValueError('제대 위치 형식 오류')
        if not isinstance(row,dict) or set(row)-{'phenomenon_ids','key_ids'} not in ({'before','after','equipment'}, {'before','after','equipment','current_remolding_ids'}, {'before','after','equipment','remolding_ids'}):
            raise ValueError('제대 비교 능력치·장비 입력 오류')
        key_modes.add('key_ids' in row)
        if 'key_ids' in row:
            key_ids = row['key_ids']
            if not isinstance(key_ids,dict) or set(key_ids)!={'before','after'}:
                raise ValueError('추천 전후 키 ID 필요')
            validate_key_comparison(key_ids['before'],key_ids['after'])
        phenomenon_modes.add('phenomenon_ids' in row)
        if 'phenomenon_ids' in row:
            ids = row['phenomenon_ids']
            if not isinstance(ids,dict) or set(ids)!={'before','after'}:
                raise ValueError('추천 전후 현상 ID 필요')
            for side in ('before','after'):
                required_phenomenon_fields(ids[side])
            if set(ids['before'])-direct.keys()!=set(ids['after'])-direct.keys():
                raise ValueError('직접 타격 외 현상 변경은 계산할 수 없습니다.')
        mode = 'changed'  if 'remolding_ids' in row else 'fixed' if 'current_remolding_ids' in row else 'none'
        modes.add(mode)
        if mode == 'changed':
            ids = row['remolding_ids']
            if not isinstance(ids,dict) or set(ids) != {'before','after'}:
                raise ValueError('추천 전후 리몰딩 합산 특성 필요')
            _, old_unmodeled = plan_remolding_ids(ids['before'])
            _, new_unmodeled = plan_remolding_ids(ids['after'])
            if set(old_unmodeled) != set(new_unmodeled):
                raise ValueError('직접 타격 외 리몰딩 변경은 계산할 수 없습니다.')
        elif mode == 'fixed':
            plan_remolding_ids(row['current_remolding_ids'])
        for side in ('before','after'):
            _panel(row[side])
        equipment = row['equipment']
        if not isinstance(equipment,dict) or set(equipment) != {'before','after'}:
            raise ValueError('제대 비교 장비 입력 오류')
        for side in ('before','after'):
            ids = equipment[side]
            if not isinstance(ids,dict) or set(ids) != {'weapon_skill_id','set_skill_id'}:
                raise ValueError('미해석 장비 또는 장비 입력 오류')
            required_effect_state_fields(**ids)
    if len(key_modes)>1:
        raise ValueError('전체 제대원에 동일한 키 비교 범위 필요')
    if len(phenomenon_modes)>1:
        raise ValueError('전체 제대원에 동일한 현상 비교 범위 필요')
    if len(modes)>1:
        raise ValueError('모든 제대원에 동일한 리몰딩 비교 범위가 필요합니다.')
    return deepcopy(members)


def reviewed_plan_members(preview, *, include_current_remolding=False):
    """Extract only a fully scored preview, never silently omit a member."""
    names = preview.get('names', {})
    details = preview.get('panel_details', {})
    selections = preview.get('reviewed_effect_selection', {})
    if not names or set(names) != set(details) or set(names) != set(selections):
        raise ValueError('제대 전체의 검증된 능력치와 장비 효과가 필요합니다.')
    members = {pos: dict(details[pos], equipment=selections[pos]) for pos in names}
    if include_current_remolding:
        traits = preview.get('current_remolding_details', {})
        if set(traits)!=set(names):
            raise ValueError('현재 리몰딩 장착 정보가 모든 제대원에 필요합니다.')
        for pos,row in members.items():
            row['current_remolding_ids'] = [r['option_id'] for r in traits[pos]]
    return _members(members)


def scenario_template(members):
    """Every unresolved battle input is null, not a hidden false/zero default."""
    members = _members(members)
    states = {}
    for pos,row in members.items():
        hit = {key:None for key in ('target_defense','skill_multiplier','weakness_count','cover_multiplier','count')}
        for side in ('before','after'):
            hit[side] = {key:None for key in ('attack_buff_percent','crit_rate_bonus_pp','crit_damage_bonus_pp','damage_bonus_percent','fixed_damage')}
            state = {key:None for key in ('hp_permille','out_of_turn','damage_kind','element','shielded','melee')}
            state.update({key:None for key in required_effect_state_fields(**row['equipment'][side])})
            ids = remolding_for_side(row, side)
            if ids is not None:
                state.update({key:None for key in required_plan_remolding_fields(ids)})
            hit[side+'_state'] = state
            if 'key_ids' in row:
                hit[side+'_key_confirmations'] = key_confirmation_template(row['key_ids'][side])
            phen = phenomenon_for_side(row,side)
            if phen is not None:
                hit[side+'_phenomenon_state'] = {k:None for k in required_phenomenon_fields(phen)}
        states[pos] = [hit]
    return {'schema':SCHEMA,'revision':REVISION,'stacking_model':'assume_additive',
            'members':members,'scenarios':[{'name':'조건 1','members':states}]}


def compare_plan_review(*, schema, revision, stacking_model, members, scenarios):
    """Compare complete fixed plans under each explicit scenario.

    Equipment IDs may not be overridden per hit. Each scenario must contain
    all members. No weighted scenario aggregation or inferred probabilities.
    """
    if schema != SCHEMA or revision != REVISION or stacking_model != 'assume_additive':
        raise ValueError('제대 비교 스키마·리비전·연산 가정 오류')
    members = _members(members)
    if not isinstance(scenarios,list) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise ValueError('비교 조건은 1~16개여야 합니다.')
    result, names = [], set()
    with localcontext() as ctx:
        ctx.prec = 256
        for scenario in scenarios:
            if not isinstance(scenario,dict) or set(scenario) != {'name','members'}:
                raise ValueError('제대 비교 조건 형식 오류')
            name = scenario['name']
            if not isinstance(name,str) or not name.strip() or len(name)>100 or name in names:
                raise ValueError('제대 비교 조건 이름 오류 또는 중복')
            names.add(name)
            inputs = scenario['members']
            if not isinstance(inputs,dict) or set(inputs)!=set(members):
                raise ValueError('모든 제대원의 조건을 입력해야 합니다.')
            rows, totals = {}, {'before':Decimal(0),'after':Decimal(0)}
            for pos,member in members.items():
                hits = inputs[pos]
                if not isinstance(hits,list) or not 1<=len(hits)<=MAX_GROUPS:
                    raise ValueError('제대원별 타격 그룹은 1~64개여야 합니다.')
                prepared = []
                traits = []
                phenomena = []
                for hit in hits:
                    if not isinstance(hit,dict) or not {'before_state','after_state'}<=set(hit) or {'before_context','after_context'} & set(hit):
                        raise ValueError('타격별 상태 필요: 장비 변경 입력 금지')
                    phen_fields = {'before_phenomenon_state','after_phenomenon_state'}
                    expected_phen_fields = phen_fields if 'phenomenon_ids' in member else set()
                    if phen_fields & set(hit) != expected_phen_fields:
                        raise ValueError('현상 상태 누락 또는 미지원 입력')
                    key_fields = {'before_key_confirmations','after_key_confirmations'}
                    if key_fields & set(hit) != (key_fields if 'key_ids' in member else set()):
                        raise ValueError('키 효과 확인 누락 또는 미지원 입력')
                    row = {key:value for key,value in hit.items() if key not in ('before_state','after_state') and key not in phen_fields|key_fields}
                    trace = {}
                    phen_trace = {}
                    for side in ('before','after'):
                        state = hit[side+'_state']
                        ids = remolding_for_side(member, side)
                        if ids is not None:
                            resolved = resolve_plan_remolding(revision=revision,stacking_model=stacking_model,
                                        ids=ids,state=state)
                            if not isinstance(row.get(side),dict):
                                raise ValueError('수동 효과 입력 필요')
                            effects = dict(row[side])
                            for channel,amount in resolved['assumed_additive_totals'].items():
                                effects[channel] = _number(effects.get(channel),channel)+amount
                            row[side] = effects
                            trace[side] = resolved
                            state = {k:v for k,v in state.items() if k!='target_boss'}
                        phen_ids = phenomenon_for_side(member,side)
                        if phen_ids is not None:
                            phen_state = hit[side+'_phenomenon_state']
                            if not isinstance(phen_state,dict) or any(phen_state[k]!=state[k] for k in set(phen_state)&set(state)):
                                raise ValueError('장비·현상 전투 상태 불일치')
                            resolved = resolve_phenomenon_hit(revision=revision,stacking_model=stacking_model,active_skill_ids=phen_ids,state=phen_state)
                            if not isinstance(row.get(side),dict):
                                raise ValueError('수동 효과 입력 필요')
                            effects = dict(row[side])
                            for channel in ('damage_bonus_percent','crit_damage_bonus_pp'):
                                effects[channel] = _number(effects.get(channel),channel)+resolved[channel]
                            row[side] = effects
                            phen_trace[side] = resolved
                        row[side+'_context'] = dict(member['equipment'][side],state=state)
                        if 'key_ids' in member:
                            row[side+'_context'].update(key_ids=member['key_ids'][side],
                                                       key_confirmations=hit[side+'_key_confirmations'])
                    prepared.append(row)
                    traits.append(trace)
                    phenomena.append(phen_trace)
                try:
                    value = compare_effect_scenarios(revision=revision,stacking_model=stacking_model,
                            before=member['before'],after=member['after'],hits=prepared)
                except (ValueError, TypeError, KeyError) as exc:
                    raise ValueError(f'{name} · {pos}번: {exc}') from exc
                pair = value['expected_total']
                for side in ('before','after'):
                    totals[side] += pair[side]
                rows[pos] = {'expected_total':pair,'difference':value['difference'],'hit_count':value['hit_count']}
                coefficient_refs = [r.get('skill_coefficient_reference') for r in value['groups']]
                if any(r is not None for r in coefficient_refs):
                    rows[pos]['skill_coefficient_references'] = coefficient_refs
                variant_refs = [r.get('skill_coefficient_references_by_side') for r in value['groups']]
                if any(r is not None for r in variant_refs):
                    rows[pos]['skill_coefficient_references_by_side'] = variant_refs
                if 'key_ids' in member:
                    rows[pos]['key_effects'] = [{side:entry[side]['key_effects'] for side in ('before','after')} for entry in value['effect_trace']]
                if 'phenomenon_ids' in member:
                    rows[pos]['phenomenon_effects'] = phenomena
                if remolding_for_side(member, 'before') is not None:
                    rows[pos]['remolding_effects'] = traits
            declines = [pos for pos,row in rows.items() if row['difference']<0]
            result.append({'name':name,'members':rows,'expected_total':totals,
                           'difference':totals['after']-totals['before'],'declining_positions':declines})
    regressions = sum(len(row['declining_positions']) for row in result)
    return {'schema':SCHEMA,'revision':revision,'model_status':'community_research_only',
            'current_remolding_included':all(remolding_for_side(m, 'before') is not None for m in members.values()),
            'remolding_comparison_mode': 'explicit_changed_conditional' if all('remolding_ids' in m for m in members.values()) else 'fixed_current' if all('current_remolding_ids' in m for m in members.values()) else 'none',
            'key_comparison_included':all('key_ids' in m for m in members.values()),
            'unmodeled_key_ids_by_side':{p:{side:unmodeled_key_ids(m['key_ids'][side]) for side in ('before','after')} for p,m in members.items() if 'key_ids' in m},
            'phenomenon_comparison_included':all('phenomenon_ids' in m for m in members.values()),
            'unmodeled_phenomenon_ids_by_side':{p:{side:sorted(set(phenomenon_for_side(m,side))-supported_phenomenon_hit_rules().keys()) for side in ('before','after')} for p,m in members.items() if 'phenomenon_ids' in m},
            'unmodeled_remolding_ids_by_side':{p:{side:plan_remolding_ids(remolding_for_side(m,side))[1] for side in ('before','after')} for p,m in members.items() if remolding_for_side(m,'before') is not None},
            'unmodeled_remolding_ids':{p:plan_remolding_ids(m['current_remolding_ids'])[1] for p,m in members.items() if 'current_remolding_ids' in m},
            'scope':'fixed complete plans; own-hit reviewed effects and caller conditions only; optional explicitly confirmed key, fixed or changed conditional remolding and phenomenon subsets; changed unmodeled traits rejected; unchanged unmodeled traits excluded; no gear ownership validation, game validation, probability weighting, ally/summon propagation or plan changes',
            'scenarios':result,'member_scenario_comparisons':len(members)*len(result),
            'regression_count':regressions,'all_members_non_decreasing':regressions==0,
            'any_improvement':any(row['difference']>0 for scenario in result for row in scenario['members'].values())}
