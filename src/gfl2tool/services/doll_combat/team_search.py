"""Exhaustive bounded order search over explicit single-turn action templates."""
from copy import deepcopy

from .sentinel_lainie import persona_research_event
from .receipts import _events, _int, _shape
from .active_buffs import validate_duration_batch, SKILL_BUFF_EVENTS, VARIANT_CHILD_FIELD, variant_child_reference, BOUND_BUFF_EVENTS, bound_buff_fields
from .team_action_effects import HIT_OBSERVATIONS, OPTIONAL_HITS, hit_observation_fields, validate_hit_observations, compile_hit_observations, bind_hit_observation, validate_observed_followup_hits
from .team_branches import MAX_DEPTH, _compare_team_branches
from .team_survival import SEARCH_SURVIVAL_EVENTS, validate_search_survival
from .team_summons import SUMMON_EVENTS, SOURCE_FIELDS, spawn_binding_fields
from .summon_sources import summon_attack_fields
from .team_resources import COMMAND_GAIN_EVENT, DERIVED_CAST_EVENTS, DISPATCH_EVENT, OPCODE13_EVENT
from .variant_casts import resource_only_variant_reference
from .followup_state import state_fields
from .status_callbacks import STATUS_FIELDS, STATUS_FORECAST_EVENT, STATUS_FORECAST_FIELDS
from .observed_attack_damage import callback_context_fields
from .extra_slot_attacks import EXTRA_ATTACK_EVENT, extra_attack_fields
from .extra_slot_effects import EXTRA_EFFECT_EVENT, validate_extra_effect
from .buff_chains import CHAIN_EVENTS, validate_chain_event
from .observed_followups import TYPED_EVENT, TYPED_FIELDS, CHILD_ATTACK_EVENT, CHILD_ATTACK_FIELDS, COMMAND_ATTACK_EVENT
from .sentinel_makiatto import SKILL_CRITICAL_CHAINS
from .peritya_support import ROSTER_SUPPORT_EVENT
from .roster_springfield import TALIS_SUPPORT, OVERFLOW_SELECT
from .sentinel_klukai import SKILL_RECAST_ELIGIBILITY
from .support_vector import FIXED_SPLASH
from .vanguard_daiyan import AFFINE_RECEIPTS, STACK_MECHANICS

MAX_SEARCH_NODES = 400
MAX_TEMPLATES = 24

CAST_OBSERVATIONS = {
    'team_shield_grant': ('source_basis_value', 'confirmed_other_allies', 'recipients'),
    'team_heal': ('command_index', 'basis_value', 'recipients'),
    'stability_recovery': ('command_index', 'recipients'),
}



def _prepare_templates(actions, *, max_templates=MAX_TEMPLATES):
    if not isinstance(actions, list) or not 1 <= len(actions) <= max_templates:
        raise ValueError(f'행동 템플릿 1~{max_templates}개 필요')
    templates = deepcopy(actions)
    names = set()
    for action in templates:
        _shape(action, ('id', 'unit_id', 'candidate', 'events'))
        name = action['id']
        if not isinstance(name, str) or not 1 <= len(name) <= 64 or name in names:
            raise ValueError('고유 행동 ID 필요')
        names.add(name)
        unit = _int(action['unit_id'], 1, 1000000, '행동 인형')
        candidate = action['candidate']
        _shape(candidate, ('skill_id', 'spent_points', 'cooldown_on_use', 'other_requirements_confirmed') + (('replacement',) if 'replacement' in candidate else ()))
        replacement = candidate.get('replacement')
        if 'replacement' in candidate:
            _shape(replacement, ('selection', 'confirmed_shared_cooldown_slot'))
            _shape(replacement['selection'], ('rank', 'skill_id', 'source_skill_id', 'replacement_record_id', 'replacement_confirmed'))
            if replacement['selection']['source_skill_id'] != candidate['skill_id']:
                raise ValueError('교체 시전의 기본 슬롯 불일치')
        sid = _int(candidate['skill_id'], 1, 1000000000, '행동 스킬')
        resource_variant = replacement is not None and resource_only_variant_reference(sid,replacement['selection']) is not None
        tail = action['events']
        if not isinstance(tail, list) or len(tail) > 62:
            raise ValueError('행동 후속 이벤트 목록 필요')
        linked = False
        gain_seen = False
        dispatch_seen = set()
        opcode13_seen = False
        primary = []
        support_refs = set()
        water_refs = set()
        talis_refs = set()
        callback_refs = set()
        summon_states = {}
        recast_stage = 0
        recast_hits = 0
        outcome_seen = False
        stack_kinds = set()
        observed_hits, observed_casts, remolding_triggers = set(), set(), set()
        for raw_event in tail:
            event = raw_event
            if isinstance(event, dict) and 'hit_observations' in event:
                if event.get('event') in ('summon_attack_observed', 'peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed', TYPED_EVENT, CHILD_ATTACK_EVENT, COMMAND_ATTACK_EVENT, EXTRA_ATTACK_EVENT):
                    validate_observed_followup_hits(event)
                elif event.get('event') not in ('confirmed_hit','makiatto_first_hit','makiatto_second_hit','klukai_drift_primary','vector_fixed_splash','daiyan_attack','qiongjiu_support','qiongjiu_support_if_available','klukai_recast_hit_if_available',ROSTER_SUPPORT_EVENT):
                    raise ValueError('타격 이벤트의 효과 확인만 지원')
                else:
                    validate_hit_observations(event['hit_observations'])
                event = {k:v for k,v in event.items() if k!='hit_observations'}
            if not isinstance(event, dict):
                raise ValueError('행동 후속 이벤트 형식 오류')
            kind = event.get('event')
            if resource_variant and kind not in (COMMAND_GAIN_EVENT, DISPATCH_EVENT):
                raise ValueError('지수 전용 교체 시전은 독립 지수/호출 명령만 지원')
            if replacement is not None and not resource_variant and kind not in ('confirmed_hit', 'team_resource_cast_hits', 'observe_remove', 'observe_stack_delta', 'confirmed_duration_tick', 'confirmed_duration_batch', *SKILL_BUFF_EVENTS, *HIT_OBSERVATIONS):
                raise ValueError('교체 시전은 직접 타격과 명시 관측만 지원')
            if kind in ('confirmed_hit', 'makiatto_first_hit', 'makiatto_second_hit', 'klukai_drift_primary', 'vector_fixed_splash', 'daiyan_attack'):
                _shape(event, ('event', 'hit') + (('burn_debuff_confirmed','fixed_target_ids','effective_attack_at_fixed_event') if kind == 'vector_fixed_splash' else ()))
                hit = event['hit']
                if (linked or not isinstance(hit, dict) or type(hit.get('attacker_id')) is not int
                        or hit['attacker_id'] != unit or not isinstance(hit.get('selection'), dict)
                        or type(hit['selection'].get('skill_id')) is not int
                        or (hit['selection'] != replacement['selection'] if replacement is not None else
                            hit['selection']['skill_id'] != (SKILL_RECAST_ELIGIBILITY.get(sid,(None,))[0] if kind=='klukai_drift_primary' else sid) or 'source_skill_id' in hit['selection'])):
                    raise ValueError('템플릿의 동일 시전 타격 필요')
                if kind == 'klukai_drift_primary' and (sid not in (10520401,10520402,10520403) or replacement is not None or primary):
                    raise ValueError('결전기 최초 자식 타격 1회 필요')
                if sid in SKILL_CRITICAL_CHAINS and kind == 'confirmed_hit':
                    raise ValueError('마키아토 치명 연계 전용 타격 필요')
                if kind.startswith('makiatto_') and sid not in SKILL_CRITICAL_CHAINS:
                    raise ValueError('마키아토 치명 연계 스킬 필요')
                if kind == 'vector_fixed_splash' and (sid not in FIXED_SPLASH or primary):
                    raise ValueError('벡터 단일 원본 타격 필요')
                if kind == 'daiyan_attack' and sid not in AFFINE_RECEIPTS:
                    raise ValueError('대연 검토 일차식 필요')
                if recast_stage:
                    raise ValueError('재시전 판정 후 원본 타격 추가 불가')
                primary.append(kind)
            elif kind == 'klukai_cast_result':
                _shape(event, ('event','hit_count','kill_count','boss_hit'))
                if sid not in SKILL_RECAST_ELIGIBILITY or recast_stage or linked:
                    raise ValueError('클루카이 원본 시전 판정 1회 필요')
                recast_stage = 1
            elif kind == 'klukai_recast_hit_if_available':
                _shape(event, ('event','hit'))
                h = event['hit']
                if (recast_stage not in (1,2) or not isinstance(h,dict) or h.get('attacker_id') != unit
                        or not isinstance(h.get('selection'),dict) or h['selection'].get('skill_id') != SKILL_RECAST_ELIGIBILITY[sid][0]):
                    raise ValueError('클루카이 동일 시전 후속 타격 필요')
                recast_stage = 2
                recast_hits += 1
            elif kind == 'klukai_recast_end_if_available':
                _shape(event, ('event',))
                if recast_stage != 2:
                    raise ValueError('재시전 타격 후 종료 필요')
                recast_stage = 3
            elif kind == 'daiyan_stack_event':
                _shape(event, ('event','stack_event'))
                sub = event['stack_event']
                if not isinstance(sub,dict):
                    raise ValueError('대연 스택 이벤트 필요')
                sk = sub.get('event')
                if sk == 'confirmed_action_start':
                    _shape(sub, ('event',))
                    if primary:
                        raise ValueError('대연 행동 시작은 공격 이전 필요')
                elif sk in ('confirmed_ultimate','confirmed_stack_skill'):
                    _shape(sub, ('event','skill_id'))
                    allowed = STACK_MECHANICS['ultimate' if sk == 'confirmed_ultimate' else 'gain_skill']
                    if sub['skill_id'] != sid or sid not in allowed:
                        raise ValueError('대연 동일 시전 스택 필요')
                else:
                    raise ValueError('자동 탐색 미지원 스택 이벤트')
                if sk in stack_kinds:
                    raise ValueError('동일 스택 이벤트 중복')
                stack_kinds.add(sk)
            elif kind == 'team_resource_cast_outcome':
                _shape(event, ('event','evidence') + (('source_buff_id','command_indices') if 'source_buff_id' in event or 'command_indices' in event else ()))
                if outcome_seen or type(event['evidence']) is not bool:
                    raise ValueError('시전 결과 1회 확인 필요')
                outcome_seen = True
            elif kind == OVERFLOW_SELECT:
                _shape(event, ('event','recipient_id'))
                _int(event['recipient_id'],1,1000000,'회복 대상')
                if sid not in (10470701,10470702) or len(tail)!=1 or event['recipient_id']==unit:
                    raise ValueError('회복 단독 시전 및 다른 아군 대상 필요')
            elif kind == TALIS_SUPPORT:
                _shape(event, ('event','unit_id','trigger_hit_index'))
                recipient = _int(event['unit_id'],1,1000000,'타리스 제공자')
                ref = _int(event['trigger_hit_index'],0,len(primary)-1,'원인 타격 인덱스')
                if recipient == unit or (recipient,ref) in talis_refs or primary != ['confirmed_hit']:
                    raise ValueError('다른 인형의 단일 직접 타리스 원인 필요')
                talis_refs.add((recipient,ref))
            elif kind in ('qiongjiu_support', 'qiongjiu_support_if_available', ROSTER_SUPPORT_EVENT, 'tololo_water_stack'):
                recast_source = kind == ROSTER_SUPPORT_EVENT and 'reviewed_recast_source' in event
                fields = ('event', 'unit_id', 'reviewed_recast_source' if recast_source else 'trigger_hit_index')
                is_support = kind != 'tololo_water_stack'
                _shape(event, fields + ('in_range', 'hit', 'moved_before', 'remaining_movement') + tuple(k for k in ('leap_hit','leap_hit_observations','leap_gain','leap_movement_bonus_percent','reviewed_source_area') if k in event) if kind == ROSTER_SUPPORT_EVENT else fields + ('in_range', 'hit') if is_support else fields)
                if kind == ROSTER_SUPPORT_EVENT and 'leap_hit_observations' in event:
                    if 'leap_hit' not in event:
                        raise ValueError('도약 지원 타격 필요')
                    validate_hit_observations(event['leap_hit_observations'])
                recipient = _int(event['unit_id'], 1, 1000000, '연계 인형')
                if recast_source:
                    if event['reviewed_recast_source'] is not True or recast_stage != 2 or recast_hits != 1 or primary != ['klukai_drift_primary']:
                        raise ValueError('단일 기본 결전기 재시전 지원 원인 필요')
                    ref = 'recast'
                else:
                    ref = _int(event['trigger_hit_index'], 0, len(primary)-1, '원인 타격 인덱스')
                refs = support_refs if is_support else water_refs
                if recipient == unit or (recipient, ref) in refs:
                    raise ValueError('다른 인형의 고유 원인 타격 필요')
                refs.add((recipient, ref))
            elif kind in SUMMON_EVENTS:
                if persona_research_event(event):
                    raise ValueError('페르소나 관측의 순위 탐색 미지원')
                extra = {'summon_spawn_observed': SOURCE_FIELDS,
                         'summon_attack_observed': ('target_id','skill_id','attack_command_index'),
                         'summon_remove_observed': ()}
                _shape(event, ('event','summon_instance_id') + extra[kind]
                       + (summon_attack_fields(event) if kind == 'summon_attack_observed' else ())
                       + (state_fields(event, summon=True) if kind == 'summon_attack_observed' else ())
                       + (spawn_binding_fields(event, template=True) if kind == 'summon_spawn_observed' else ()))
                instance = _int(event['summon_instance_id'],1,1000000,'소환물 인스턴스')
                if kind == 'summon_spawn_observed':
                    if instance in summon_states:
                        raise ValueError('템플릿 내 소환물 ID 재사용 금지')
                    summon_states[instance] = True
                elif summon_states.get(instance) is False:
                    raise ValueError('제거된 소환물 후속 이벤트 금지')
                elif kind == 'summon_remove_observed':
                    summon_states[instance] = False
            elif kind in (CHILD_ATTACK_EVENT, COMMAND_ATTACK_EVENT):
                _shape(event, ('event',) + CHILD_ATTACK_FIELDS + (('damage_context',) if 'damage_context' in event else ())
                       + (('formula_observation',) if 'formula_observation' in event else ()))
                if event['activation_observed'] is not True:
                    raise ValueError('후속 공격 발동 명시 관측 필요')
            elif kind == EXTRA_ATTACK_EVENT:
                _shape(event, ('event',) + extra_attack_fields(event))
                _int(event['unit_id'],1,1000000,'추가 공격 인형')
                if event['activation_observed'] is not True:
                    raise ValueError('추가 공격 발동 명시 관측 필요')
            elif kind == TYPED_EVENT:
                _shape(event, ('event',) + TYPED_FIELDS + callback_context_fields(event))
                _int(event['unit_id'], 1, 1000000, '콜백 인형')
                if event['activation_observed'] is not True:
                    raise ValueError('유형 콜백 발동 명시 관측 필요')
            elif kind in ('peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed', STATUS_FORECAST_EVENT):
                if kind == STATUS_FORECAST_EVENT:
                    _shape(event, ('event','trigger_hit_index') + STATUS_FORECAST_FIELDS + callback_context_fields(event))
                else:
                    _shape(event, ('event','unit_id','trigger_hit_index','target_id','buff_id','skill_id','effective_attack')
                       + (STATUS_FIELDS if kind == 'status_callback_observed' else ('activation_observed',) if kind == 'doll_callback_observed' else ())
                       + callback_context_fields(event))
                if kind not in ('peritya_callback_observed', STATUS_FORECAST_EVENT) and event['activation_observed'] is not True:
                    raise ValueError('후속 공격 발동 명시 관측 필요')
                recipient = _int(event['unit_id'], 1, 1000000, '후속 공격 인형')
                ref = _int(event['trigger_hit_index'], 0, len(primary)-1, '원인 타격 인덱스')
                if recipient == unit or (recipient, ref) in callback_refs:
                    raise ValueError('다른 인형의 고유 후속 공격 원인 타격 필요')
                callback_refs.add((recipient, ref))
            elif kind in CHAIN_EVENTS:
                validate_chain_event(event)
            elif kind == EXTRA_EFFECT_EVENT:
                validate_extra_effect(event)
            elif kind in BOUND_BUFF_EVENTS:
                _shape(event, ('event',) + bound_buff_fields(event))
            elif kind in SKILL_BUFF_EVENTS:
                fields = ('event', 'skill_id', 'source_skill_id', 'command_index', 'recipient_id', 'buff_id', 'source_unit_id')
                if kind != 'observe_skill_remove':
                    fields += ('observed_stacks', 'remaining_confirmed_ticks')
                if kind == 'observe_replace':
                    fields += ('replaced_buff_id',)
                if replacement is not None and VARIANT_CHILD_FIELD in event:
                    fields += (VARIANT_CHILD_FIELD,)
                _shape(event, fields)
                if (type(event['source_unit_id']) is not int or event['source_unit_id'] != unit
                        or type(event['skill_id']) is not int or event['skill_id'] != (replacement['selection']['skill_id'] if replacement is not None else sid)):
                    raise ValueError('템플릿의 동일 시전 버프 필요')
                if replacement is not None:
                    variant_child_reference(event)
            elif kind in ('observe_remove', 'observe_stack_delta', 'confirmed_duration_tick'):
                _shape(event, ('event','recipient_id','buff_id') + (('stacks_before','delta') if kind=='observe_stack_delta' else ()))
                _int(event['recipient_id'],1,1000000,'수신자')
                _int(event['buff_id'],1,10**12,'버프')
                if kind == 'observe_stack_delta':
                    prior = _int(event['stacks_before'],1,1000000,'이전 스택')
                    delta = _int(event['delta'],-1000000,1000000,'스택 증감')
                    if not delta or not 0 <= prior+delta <= 1000000:
                        raise ValueError('스택 증감 범위 오류')
            elif kind == 'confirmed_duration_batch':
                _shape(event, ('event','buffs'))
                validate_duration_batch(event['buffs'])
            elif kind in HIT_OBSERVATIONS:
                _shape(event, hit_observation_fields(event) + ('hit_index',))
                ref = _int(event['hit_index'], 0, len(primary)-1, '관측 원인 타격 인덱스')
                if (kind, ref) in observed_hits:
                    raise ValueError('같은 타격의 중복 효과 확인 금지')
                observed_hits.add((kind, ref))
            elif kind in SEARCH_SURVIVAL_EVENTS:
                validate_search_survival(event, actor=unit)
            elif kind in CAST_OBSERVATIONS:
                _shape(event, ('event',) + CAST_OBSERVATIONS[kind])
                command = _int(event['command_index'], 0, 1000000, '보조 명령 번호') if 'command_index' in event else None
                key = (kind, command)
                if key in observed_casts:
                    raise ValueError('같은 시전의 중복 보조 명령 금지')
                observed_casts.add(key)
            elif kind in ('remolding_action_end','remolding_ally_cleanse'):
                _shape(event, ('event','confirmed_eligible') + (('max_hp',) if kind=='remolding_action_end' else ()))
                if event['confirmed_eligible'] is not True or kind in remolding_triggers:
                    raise ValueError('동일 행동 내 리몰딩 발동 1회 확인 필요')
                remolding_triggers.add(kind)
            elif kind == 'team_equipment_state_event':
                _shape(event, ('event', 'transition'))
                if not isinstance(event['transition'], str):
                    raise ValueError('장비 상태 전이 문자열 필요')
            elif kind == OPCODE13_EVENT:
                _shape(event, ('event','command_index','raw_operand','activation_observed'))
                _int(event['command_index'],0,1024,'원시 명령 번호')
                _int(event['raw_operand'],1,10**12,'원시 인자')
                if opcode13_seen or event['activation_observed'] is not True:
                    raise ValueError('opcode13 명령 1회 관측 필요')
                opcode13_seen = True
            elif kind == DISPATCH_EVENT:
                _shape(event, ('event', 'command_index', 'raw_actor_operand', 'activation_observed')
                       + (('source_skill_id','edge_index') if 'source_skill_id' in event or 'edge_index' in event else ()))
                _int(event['command_index'], 0, 1024, '호출 명령 번호')
                _int(event['raw_actor_operand'], 1, 10**12, '호출 인자')
                if 'source_skill_id' in event:
                    _int(event['source_skill_id'],1,10**12,'호출 원본 스킬')
                    if event['edge_index'] is not None:
                        _int(event['edge_index'],0,1024,'후속 참조 번호')
                    key = (event['source_skill_id'],event['edge_index'],event['command_index'])
                else:
                    key = None
                if key in dispatch_seen or (dispatch_seen and (key is None or None in dispatch_seen)) or event['activation_observed'] is not True:
                    raise ValueError('시전 호출 명령 중복 관측 금지')
                dispatch_seen.add(key)
            elif kind == COMMAND_GAIN_EVENT:
                _shape(event, ('event', 'command_index', 'activation_observed')
                       + (('confirmed_recipient_equivalence',) if 'confirmed_recipient_equivalence' in event else ()))
                _int(event['command_index'], 0, 1024, '지수 명령 번호')
                if gain_seen or event['activation_observed'] is not True or event.get('confirmed_recipient_equivalence', True) is not True:
                    raise ValueError('시전 연결 지수 획득 발동 1회 확인 필요')
                gain_seen = True
            elif kind == 'team_resource_cast_gain':
                if 'recipient_count' in event:
                    _shape(event, ('event', 'recipient_count'))
                    _int(event['recipient_count'], 0, 64, '확인된 지수 획득 대상 수')
                else:
                    _shape(event, ('event',))
                if gain_seen:
                    raise ValueError('시전 연결 지수 획득은 1회만 필요')
                gain_seen = True
            elif kind in ('team_resource_cast_hits', 'team_resource_peritya_reduction') or kind in DERIVED_CAST_EVENTS:
                _shape(event, ('event',) + (('confirmed_complete',) if kind in DERIVED_CAST_EVENTS else ()))
                if kind in DERIVED_CAST_EVENTS and event['confirmed_complete'] is not True:
                    raise ValueError('전체 타격 명시 확인 필요')
                if linked:
                    raise ValueError('템플릿의 시전 타격 연결은 1회만 필요')
                linked = True
            else:
                raise ValueError('자동 탐색에서 지원하지 않는 후속 이벤트')
        if resource_variant and not gain_seen:
            raise ValueError('지수 전용 교체 시전의 지수 명령 관측 필요')
        if replacement is not None and not resource_variant and (not primary or not linked):
            raise ValueError('교체 시전의 직접 타격 및 전체 타격 연결 필요')
        if talis_refs and primary != ['confirmed_hit']:
            raise ValueError('다인 타리스 단일 직접 타격 필요')
        if recast_stage not in (0,3):
            raise ValueError('클루카이 재시전 전체 템플릿 필요')
        if sid in SKILL_CRITICAL_CHAINS:
            expected = ['makiatto_first_hit']
            if SKILL_CRITICAL_CHAINS[sid][1]:
                expected.append('makiatto_second_hit')
            if primary != expected:
                raise ValueError('마키아토 치명 연계 전체 타격 필요')
    return templates


def _compile_tail(action, cast):
    unit = action['unit_id']
    tail = []
    hits = []
    recast_origin = None
    recast_hit = None
    for event in action['events']:
        n = cast + len(tail) + 1
        item = dict(deepcopy(event), occurrence=n)
        observations = item.pop('hit_observations', [])
        leap_observations = item.pop('leap_hit_observations', [])
        paired = item['event']==ROSTER_SUPPORT_EVENT and 'leap_hit' in item
        if item['event'] in ('confirmed_hit', 'makiatto_first_hit', 'makiatto_second_hit', 'klukai_drift_primary', 'vector_fixed_splash', 'daiyan_attack'):
            if item['event'] != 'confirmed_hit':
                item['unit_id'] = unit
                if item['event'] == 'klukai_drift_primary':
                    item['cast_occurrence'] = cast
                if item['event'] == 'makiatto_second_hit':
                    item['first_hit'] = hits[0]
            hits.append(n)
        elif item['event'] in (TALIS_SUPPORT, 'qiongjiu_support', 'qiongjiu_support_if_available', ROSTER_SUPPORT_EVENT, 'tololo_water_stack', 'peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed', STATUS_FORECAST_EVENT):
            item['trigger_hit'] = recast_hit if item.get('reviewed_recast_source') is True else hits[item.pop('trigger_hit_index')]
        elif item['event'] == OVERFLOW_SELECT:
            item.update(unit_id=unit,cast_occurrence=cast)
        elif item['event'] in (CHILD_ATTACK_EVENT, COMMAND_ATTACK_EVENT):
            item.update(unit_id=unit,cast_occurrence=cast)
        elif item['event'] in SUMMON_EVENTS:
            item['unit_id'] = unit
            if item['event']=='summon_spawn_observed' and 'cast_binding' in item:
                item['cast_binding']['cast_occurrence'] = cast
        elif item['event'] == 'klukai_cast_result':
            recast_origin = n
            item.update(unit_id=unit, skill_id=action['candidate']['skill_id'])
        elif item['event'] in ('klukai_recast_hit_if_available','klukai_recast_end_if_available'):
            item.update(unit_id=unit, cast_occurrence=recast_origin)
            if item['event']=='klukai_recast_hit_if_available':
                recast_hit = n
        elif item['event'] == 'daiyan_stack_event':
            item['unit_id'] = unit
        elif item['event'] in HIT_OBSERVATIONS:
            hit_id = hits[item.pop('hit_index')]
            item = bind_hit_observation({k:v for k,v in item.items() if k!='occurrence'},hit_id,unit,n)
        elif item['event'] in BOUND_BUFF_EVENTS:
            item.update(unit_id=unit, cast_occurrence=cast)
        elif item['event'] in CAST_OBSERVATIONS:
            item.update(unit_id=unit, skill_id=action['candidate']['skill_id'])
        elif item['event'] in ('remolding_action_end','remolding_ally_cleanse'):
            trigger = 'eligible_action_end' if item['event']=='remolding_action_end' else 'eligible_ally_cleanse'
            item.update(event='team_remolding_event',unit_id=unit,trigger=trigger)
        elif item['event'] == 'team_equipment_state_event':
            item['unit_id'] = unit
        elif item['event'] == 'team_resource_cast_outcome':
            evidence = {k:item[k] for k in ('source_buff_id','command_indices') if k in item}
            item = dict(event='team_resource_event', occurrence=n, unit_id=unit, receipt=dict(
                event='confirmed_skill_outcome', skill_id=action['candidate']['skill_id'], cast_occurrence=cast, evidence=item['evidence'], **evidence))
        elif item['event'] in (COMMAND_GAIN_EVENT, DISPATCH_EVENT, OPCODE13_EVENT):
            item.update(unit_id=unit, cast_occurrence=cast)
        elif item['event'] == 'team_resource_cast_gain':
            receipt = dict(event='confirmed_skill_cast_gain', skill_id=action['candidate']['skill_id'], cast_occurrence=cast)
            if 'recipient_count' in item:
                receipt['recipient_count'] = item['recipient_count']
            item = dict(event='team_resource_event', occurrence=n, unit_id=unit, receipt=receipt)
        elif item['event'] in SKILL_BUFF_EVENTS and 'replacement' in action['candidate']:
            item.update(replacement=deepcopy(action['candidate']['replacement']), cast_occurrence=cast)
        elif item['event'] in ('team_resource_cast_hits', 'team_resource_peritya_reduction') or item['event'] in DERIVED_CAST_EVENTS:
            item.update(unit_id=unit, cast_occurrence=cast, cast_hit_ids=list(hits))
        tail.append(item)
        if observations:
            actor = item['hit']['attacker_id'] if 'hit' in item else item['unit_id']
            rows = compile_hit_observations(observations,n,actor,n,optional=item['event'] in OPTIONAL_HITS)
            if paired:
                for row in rows:
                    row['skill_id'] = item['hit']['selection']['skill_id']
            tail.extend(rows)
        if paired and leap_observations:
            rows = compile_hit_observations(leap_observations,n,item['unit_id'],cast+len(tail),optional=True)
            for row in rows:
                row['skill_id'] = item['leap_hit']['selection']['skill_id']
            tail.extend(rows)
    return tail


def search_team_orders(*, revision, members, model, tololo_initial, events, actions, action_count):
    """Enumerate one supplied action per distinct unit, with no inferred effects.

    Reject oversize searches rather than silently truncating permutations.
    All continuations belong to the action and use generated occurrence IDs.
    """
    prefix = deepcopy(events)
    list(_events(prefix))
    if any(persona_research_event(row) for row in prefix):
        raise ValueError('미모델 레이니 직접 타격의 순위 탐색 미지원 (분신 및 앨바 반격 관측 포함)')
    horizon = _int(action_count, 1, MAX_DEPTH, '탐색 행동 수')
    templates = _prepare_templates(actions)
    if len({a['unit_id'] for a in templates}) < horizon:
        raise ValueError('행동 수 이상의 서로 다른 인형 필요')

    count = 0
    paths = {}
    last = prefix[-1]['occurrence'] if prefix else 0

    def generate(used, path, prior, size):
        nonlocal count
        if len(path) == horizon:
            return []
        nodes = []
        for action in templates:
            unit = action['unit_id']
            if unit in used:
                continue
            count += 1
            if count > MAX_SEARCH_NODES:
                raise ValueError(f'자동 탐색 최대 {MAX_SEARCH_NODES}노드; 행동 수 또는 후보 축소 필요')
            node_id = f'n{count}'
            lineage = path + [action['id']]
            paths[node_id] = lineage
            cast = prior + 2
            tail = _compile_tail(action, cast)
            end = cast + len(tail)
            new_size = size + 2 + len(tail)
            if new_size > 64 or end > 1000000:
                raise ValueError('자동 탐색 경로의 이벤트 또는 발생 번호 상한 초과')
            nodes.append(dict(id=node_id, unit_id=unit, candidate=deepcopy(action['candidate']), events=tail,
                              children=generate(used | {unit}, lineage, end, new_size)))
        return nodes

    tree = generate(set(), [], last, len(prefix))
    result = _compare_team_branches(revision=revision, members=members, model=model, tololo_initial=tololo_initial,
                                    events=prefix, branches=tree, max_nodes=MAX_SEARCH_NODES, bind_spend=True)
    for row in result['branches']:
        row['action_ids'] = paths[row['id']]
    for group in result['comparison_groups']:
        group['best_orders'] = [paths[n] for n in group['best_ids']]
    result.update(action_count=horizon, template_count=len(templates), declared_orders=sum(len(p)==horizon for p in paths.values()),
                  ranked_orders=sum(len(g['ordered_ids']) for g in result['comparison_groups']),
                  search_scope='Exhaustive supplied template orders at fixed horizon, one cast per unit. '
                  'Explicit local followups only; optional Qiongjiu supports skip exhausted count. '
                  'No inferred movement, targets, turns, range, other effects or game legality. '
                  'Only replayable complete orders without pending followups are ranked; no silent budget truncation. Observed callback and summon damage is reported separately, not ranked.')
    return result
