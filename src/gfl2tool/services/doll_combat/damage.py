"""Rank-bound reviewed attack terms on the existing research damage model.

No target selection, cast scheduling, or full-skill damage is inferred.
The caller supplies one explicit hit row per reviewed component.
"""
from decimal import Decimal, localcontext
from contextlib import contextmanager
from contextvars import ContextVar
from .branch_copy import clone_checkpoint
from .team_replay_memo import _freeze, _decimal_key, _snapshot_bytes

from ..combat_effect_rules import compare_effect_scenarios
from ..combat_formula_research import _number
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import key_confirmation_template
from ..combat_skill_coefficients import coefficient_reference
from ..combat_scenarios import MAX_GROUPS, compare_combat_scenarios
from .profile import (doll_combat_profile, resolve_doll_skill_components,
                      resolve_doll_skill_term, _recast_receipt)


_search_selection = ContextVar('search_skill_selection', default=None)


@contextmanager
def _use_search_selection(memo):
    token = _search_selection.set(memo)
    try:
        yield
    finally:
        _search_selection.reset(token)


class _SelectionMemo:
    """One search only: exact successful skill selections, detached results."""
    def __init__(self, max_entries=128, max_bytes=2 * 1024 * 1024):
        self.entries = {}
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.retained_bytes = self.hits = self.calls = 0

    def resolve(self, revision, doll_id, selection):
        key = None
        if self.max_entries > 0 and self.max_bytes > 0:
            try:
                key = (_decimal_key(), _freeze((revision, doll_id, selection)))
                hash(key)
            except (TypeError, RecursionError):
                key = None
        if key is not None and key in self.entries:
            self.hits += 1
            return clone_checkpoint(self.entries[key])
        self.calls += 1
        result = _resolve_selection(revision, doll_id, selection)
        # Do not skip observable decimal flag changes on a later hit.
        if key is not None and key[0] == _decimal_key() and len(self.entries) < self.max_entries:
            try:
                size = _snapshot_bytes(key, result) + 256
            except (TypeError, RecursionError):
                size = self.max_bytes + 1
            if self.retained_bytes + size <= self.max_bytes:
                self.entries[key] = clone_checkpoint(result)
                self.retained_bytes += size
        return result


def _selection(revision, doll_id, selection):
    memo = _search_selection.get()
    if memo is not None:
        return memo.resolve(revision, doll_id, selection)
    return _resolve_selection(revision, doll_id, selection)


def _resolve_selection(revision, doll_id, selection):
    if not isinstance(selection, dict) or not {'rank', 'skill_id'} <= set(selection):
        raise ValueError('돌파와 스킬 ID 필요')
    rank, sid = selection['rank'], selection['skill_id']
    profile = doll_combat_profile(revision=revision, doll_id=doll_id, rank=rank)
    if 'mechty_dream_variant_id' in selection:
        # The resource slot remains the rank's normal attack. The source's
        # conditional child is explicit; no field10 replacement is inferred.
        child = coefficient_reference(10510102)
        if (set(selection) != {'rank','skill_id','mechty_dream_variant_id'} or doll_id != 1051
                or sid != 10510101 or type(selection['mechty_dream_variant_id']) is not int
                or selection['mechty_dream_variant_id'] != 10510102
                or child['source_command_summary']['opcode1_count'] != 1
                or child['source_command_summary']['literal_attack_arguments'] != [800]):
            raise ValueError('미슈티 꿈 일반공격 원본 슬롯 및 변형 확인 필요')
        return dict(position=1,mode='literal_candidate',components=[Decimal('.8')],damage_bonus_percent=Decimal(0),
                    source=dict(child,resource_slot_skill_id=10510101,runtime_activation_confirmed=False))
    variant_fields = {'rank','skill_id','source_skill_id','replacement_record_id','replacement_confirmed'}
    if set(selection) & (variant_fields - {'rank','skill_id'}):
        if (set(selection)!=variant_fields or selection['replacement_confirmed'] is not True
                or any(type(selection[k]) is not int for k in ('skill_id','source_skill_id','replacement_record_id'))
                or sid==selection['source_skill_id']):
            raise ValueError('스킬 교체 참조와 실제 변형 확인 필요')
        source_id=selection['source_skill_id']
        original=next((s for s in profile['skills'] if s['skill_id']==source_id),None)
        matches=[r for r in profile['skill_replacement_references']
                 if r['record_id']==selection['replacement_record_id'] and
                 {'source_skill_id':source_id,'variant_skill_id':sid} in r['field10_links']]
        if original is None or len(matches)!=1:
            raise ValueError('현재 돌파의 독립 field10 교체 연결 필요')
        if any(original[k] for k in ('requires_special_mechanic','skill_components','skill_damage_term','skill_recast_rule')):
            raise ValueError('복합 또는 고유 스킬 교체 계산 미지원')
        variant=coefficient_reference(sid)
        for row in (original,variant):
            summary=row.get('source_command_summary')
            if (row.get('multiplier') is None or not summary or summary['opcode1_count']!=1
                    or summary['literal_attack_arguments']!=[row['raw_coefficient']]):
                raise ValueError('교체 전후 독립 검토된 단일 직접 피해 계수 필요')
        return dict(position=original['position'], mode='literal_candidate', components=[variant['multiplier']],
                    damage_bonus_percent=Decimal(0), source=variant | dict(
                        replacement_record_id=matches[0]['record_id'], source_skill_id=source_id,
                        replacement_observed_by_caller=True,
                        replacement_runtime_rule_confirmed=False,
                        scope='one direct component only; no replacement activation, additional hits or effects inferred'))
    skill = next((s for s in profile['skills'] if type(sid) is int and s['skill_id'] == sid), None)
    if skill is None:
        raise ValueError('현재 돌파 참조에 없는 스킬')
    if skill.get('requires_special_mechanic') == 'critical_chain':
        raise ValueError('치명 연계 스킬은 combat-doll-mechanics 사용 필요')
    if skill.get('requires_special_mechanic') in ('fixed_splash', 'potential_replay'):
        raise ValueError('고유 조건부 스킬은 combat-doll-mechanics 사용 필요')
    required = {'rank', 'skill_id'}
    args = dict(revision=revision, doll_id=doll_id, rank=rank, skill_id=sid)
    bonus = 0
    recast = skill['skill_recast_rule']
    if recast and recast['conditional_damage_bonus_permille']:
        required.add('recast_evidence')
        if 'recast_evidence' not in selection:
            raise ValueError('스킬 조건부 피해 확인 입력 필요')
        _, bonus = _recast_receipt(recast, selection['recast_evidence'])
    if skill['skill_components'] is not None:
        required.add('second_target_stacks')
        if 'second_target_stacks' not in selection:
            raise ValueError('후속 타격 대상별 상태 필요')
        source = resolve_doll_skill_components(**args, second_target_stacks=selection['second_target_stacks'])
        components = [source['first_component']['multiplier'], *[r['multiplier'] for r in source['second_components']]]
        mode = 'components'
    elif skill['skill_damage_term'] is not None:
        if skill['skill_damage_term']['mode'] == 'spend_all':
            required.add('spent_points')
            if 'spent_points' not in selection:
                raise ValueError('실제 소비 지수 필요')
        source = resolve_doll_skill_term(**args, spent_points=selection.get('spent_points'))
        components = [source['multiplier']]
        mode = 'term'
    elif doll_id == 1051 and sid == 10510502 and rank >= 4 and skill['source_command_summary']['opcode1_count'] == 1 and skill['source_command_summary']['literal_attack_arguments'] == [1300]:
        source = dict(skill, scope='Reviewed direct 1300 permille only; dream fixed and next-basic effects excluded')
        components = [Decimal('1.3')]
        mode = 'literal_candidate'
    elif skill['multiplier'] is not None:
        source = skill
        components = [skill['multiplier']]
        mode = 'literal_candidate'
    else:
        raise ValueError('검토되지 않은 직접 피해 계수')
    if set(selection) != required:
        raise ValueError('스킬 선택 입력 누락 또는 중복')
    return dict(position=skill['position'], mode=mode, components=components,
                damage_bonus_percent=Decimal(bonus)/10, source=source)


def _check_context(doll_id, context):
    if not isinstance(context, dict):
        raise ValueError('장비 효과 입력 오류')
    if 'key_ids' in context:
        key_confirmation_template(context['key_ids'])
        if any(KEY_CATALOG[kid][0] != 2 and KEY_CATALOG[kid][3] != doll_id for kid in context['key_ids']):
            raise ValueError('다른 인형 전용 키')


def compare_doll_skill_damage(*, revision, doll_id, stacking_model, before, after, before_selection, after_selection, hits):
    """Compare explicit reviewed components, with optional equipment contexts.

    Each row is a single confirmed component, not a repeated attack or target
    selector. Manual bonuses exclude the selected skill and equipment rules.
    """
    if stacking_model != 'assume_additive':
        raise ValueError('피해 증가 합연산 가정 필요')
    selections = {side: _selection(revision, doll_id, selection)
                  for side, selection in (('before', before_selection), ('after', after_selection))}
    a, b = selections['before'], selections['after']
    if (a['position'], a['mode'], len(a['components'])) != (b['position'], b['mode'], len(b['components'])):
        raise ValueError('동일 스킬 위치·계수 구성·타격 수 필요')
    if not isinstance(hits, list) or not 1 <= len(hits) <= MAX_GROUPS or len(hits) != len(a['components']):
        raise ValueError('검토된 구성 요소마다 하나의 타격 상태 필요 (최대 64개)')
    required = {'target_defense', 'weakness_count', 'cover_multiplier', 'before', 'after'}
    with_context = required | {'before_context', 'after_context'}
    manual_fields = {'attack_buff_percent', 'crit_rate_bonus_pp', 'crit_damage_bonus_pp', 'damage_bonus_percent', 'fixed_damage'}
    prepared = []
    context_mode = None
    for index, hit in enumerate(hits):
        if not isinstance(hit, dict) or set(hit) not in (required, with_context):
            raise ValueError('타격 상태 형식 오류 또는 수동 계수 중복')
        has_context = set(hit) == with_context
        if context_mode is not None and context_mode != has_context:
            raise ValueError('모든 타격에서 장비 효과 입력 범위 일치 필요')
        context_mode = has_context
        row = dict(hit, count=1, skill_multiplier=a['components'][index])
        for side in ('before', 'after'):
            if not isinstance(hit[side], dict) or set(hit[side]) != manual_fields:
                raise ValueError('기타 효과 5개만 입력; 스킬 계수 중복 금지')
            selected = selections[side]
            with localcontext() as ctx:
                ctx.prec = 256
                bonus = _number(hit[side]['damage_bonus_percent'], '기타 피해 증감') + selected['damage_bonus_percent']
            row[side] = dict(hit[side], skill_multiplier=selected['components'][index], damage_bonus_percent=bonus)
            if has_context:
                _check_context(doll_id, hit[side+'_context'])
        prepared.append(row)
    if context_mode:
        result = compare_effect_scenarios(revision=revision, stacking_model=stacking_model, before=before, after=after, hits=prepared)
    else:
        result = compare_combat_scenarios(before, after, prepared)
    return dict(result, revision=revision, doll_id=doll_id, stacking_model=stacking_model,
                skill_selections=selections, equipment_contexts_included=bool(context_mode),
                scope='reviewed attack components only, optional reviewed equipment subset, explicit per-component target state; not complete skill/cast, automatic targeting, stability damage, ally effects, or DPS')
