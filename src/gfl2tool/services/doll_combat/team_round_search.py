"""Bounded multi-round exhaustive search of caller-confirmed action templates.

No implicit damage, cost, target, cooldown tick, or buff expiration. Tololo's
explicit extra-attack candidates are consumed only when the existing mechanic
reports pending. Each branch retains its own complete event history.
"""
from copy import deepcopy
from decimal import Decimal, localcontext
from itertools import groupby

from ..combat_replay_limits import TEAM_EVENT_LIMIT, team_replay_scope
from .sentinel_lainie import persona_research_event
from .status_callbacks import STATUS_FIELDS, STATUS_FORECAST_EVENT, STATUS_FORECAST_FIELDS
from .observed_attack_damage import callback_context_fields
from .extra_slot_attacks import EXTRA_ATTACK_EVENT, extra_attack_fields
from .extra_slot_effects import EXTRA_EFFECT_EVENT, validate_extra_effect
from .buff_chains import CHAIN_EVENTS, validate_chain_event
from .chain_actions import eligible_grants
from .team_resources import DEDICATED
from .mechty_area import DREAM_CAST
from .mechty_buffs import RULES as MECHTY_BUFF_RULES
from ..combat_formula_research import _number
from .peritya_support import ROSTER_SUPPORT_EVENT
from .observed_followups import TYPED_EVENT, TYPED_FIELDS
from .roster_springfield import TALIS_SUPPORT
from . import roster_springfield as sf
from .summon_sources import summon_attack_fields
from .followup_state import state_fields
from .receipts import _events, _int, _shape
from .active_buffs import validate_duration_batch
from .tololo_cooldowns import ATTACK_SKILLS, cooldown_ready
from .sentinel_qiongjiu import SUPPORT_REPLAY
from .sentinel_lainie import SUMMON_REPLAY
from .profile import _rank_catalog
from .team_readiness import review_from_replayed_state
from ..combat_effect_sequence import _TIMERS
from .team_search import _prepare_templates, _compile_tail, MAX_TEMPLATES
from .team_action_effects import validate_hit_observations, compile_hit_observations, OPTIONAL_HITS, validate_observed_followup_hits
from .team_sequence import replay_team_sequence, validate_hit_shape
from .team_keys import derived_key_hit_receipts
from .team_branches import bind_cast_spend_all
from .team_survival import SEARCH_SURVIVAL_EVENTS, validate_search_survival, survival_observation_snapshot

MAX_ROUNDS = 4
MAX_NODES = 1000
MAX_SELECTED_TEMPLATES = 64
MAX_EXTRA_ATTACKS = 3


def _pending(state):
    return bool(state['open_action_ids'] or state['makiatto_pending_first_hits']
                or any(s['extra_action_pending'] for s in state['tololo_states'].values())
                or any(not s['closed'] and (s['targets'] or s['recast_available'])
                       for s in state['klukai_recast_states'].values()))


def _turn(state):
    return max((r['turn'] for r in state['trace'] if r['event'] == 'confirmed_turn_start'), default=0)



# Both dedicated attack routes currently accept reviewed single-target hits only.
# Independent observations have their own identity and never acquire a causal
# trigger_hit from their position in a dedicated action.
INDEPENDENT_FOLLOWUP_EVENTS = frozenset((TYPED_EVENT, EXTRA_ATTACK_EVENT, EXTRA_EFFECT_EVENT, *CHAIN_EVENTS, 'summon_attack_observed'))
OBSERVED_FOLLOWUP_EVENTS = frozenset(('doll_callback_observed', 'status_callback_observed', STATUS_FORECAST_EVENT, *INDEPENDENT_FOLLOWUP_EVENTS))


def _validate_observed_followup(f, u, roster):
    kind = f['event']
    if 'hit_observations' in f:
        if kind in (EXTRA_EFFECT_EVENT, *CHAIN_EVENTS):
            raise ValueError('비공격 명령에 타격 관측 금지')
        if kind == STATUS_FORECAST_EVENT:
            raise ValueError('예측 후속 공격에 실제 타격 관측 연결 불가')
        validate_observed_followup_hits(f)
        f = {k:v for k,v in f.items() if k!='hit_observations'}
    if kind in CHAIN_EVENTS:
        validate_chain_event(f)
    elif kind == EXTRA_EFFECT_EVENT:
        validate_extra_effect(f)
    elif kind == EXTRA_ATTACK_EVENT:
        _shape(f, ('event',) + extra_attack_fields(f))
    elif kind == TYPED_EVENT:
        _shape(f, ('event',) + TYPED_FIELDS + callback_context_fields(f))
    elif kind == 'summon_attack_observed':
        if persona_research_event(f):
            raise ValueError('페르소나 관측의 순위 탐색 미지원')
        _shape(f, ('event','unit_id','summon_instance_id','target_id','skill_id','attack_command_index')
               + summon_attack_fields(f) + state_fields(f,summon=True))
        _int(f['summon_instance_id'],1,1000000,'소환물 인스턴스')
    elif kind == STATUS_FORECAST_EVENT:
        _shape(f, ('event',) + STATUS_FORECAST_FIELDS + callback_context_fields(f))
    else:
        _shape(f, ('event','unit_id','target_id','buff_id','skill_id','effective_attack')
           + (STATUS_FIELDS if kind=='status_callback_observed' else ('activation_observed',))
           + callback_context_fields(f))
    if kind not in (STATUS_FORECAST_EVENT,'summon_attack_observed') and f['activation_observed'] is not True:
        raise ValueError('후속 공격 발동 명시 관측 필요')
    recipient = _int(f['unit_id'],1,1000000,'연계 인형')
    if recipient not in roster or (kind not in INDEPENDENT_FOLLOWUP_EVENTS and recipient == u):
        raise ValueError('등록 인형 및 원인 연결 콜백의 다른 인형 필요')
    return recipient

def _can_select(action, used, actions):
    # `used` contains template IDs, not unit IDs. Primary alternatives stay exclusive.
    if action['id'] in used:
        return False
    main_used = any(a['id'] in used and a['unit_id']==action['unit_id'] and not a.get('extra_action') for a in actions)
    return main_used if action.get('extra_action') else not main_used


def _count_extra_paths(actions, horizon, parents, already):
    # Count structurally possible paths, before any observation-based pruning.
    # Stop as soon as the same global node budget would be exceeded.
    ways = [1]+[0]*horizon
    total = already
    def visit(used):
        nonlocal total
        if len(used)==horizon:
            return
        for a in actions:
            if _can_select(a, used, actions):
                ways[len(used)+1] += 1
                total += parents
                if total > MAX_NODES:
                    raise ValueError(f'다중 턴 탐색 최대 {MAX_NODES}노드; 후보 또는 턴 축소 필요')
                visit(used|{a['id']})
    visit(set())
    return ways


def _prepare_rounds(rounds, roster, *, single_selected_path=False):
    if not isinstance(rounds, list) or not 1 <= len(rounds) <= MAX_ROUNDS:
        raise ValueError('1~4턴 탐색 계획 필요')
    prepared = deepcopy(rounds)
    declared_nodes, parents = 0, 1
    dream_configs = {}
    def validate_grenade_support(a, u):
        spec = a['grenade_support']
        _shape(spec, ('unit_id','in_range','moved_before','remaining_movement','hit') + tuple(k for k in ('hit_observations','leap_hit','leap_hit_observations','leap_gain','leap_movement_bonus_percent') if k in spec))
        recipient = _int(spec['unit_id'],1,1000000,'유탄 지원 인형')
        if roster[u]['doll_id']!=1051 or recipient not in roster or roster[recipient]['doll_id']!=1021 or spec['in_range'] is not True:
            raise ValueError('미슈티 유탄의 페리티아 지원 및 사거리 확인 필요')
        validate_hit_shape(spec['hit'])
        validate_hit_observations(spec.get('hit_observations',[]))
        if 'leap_hit' in spec:
            validate_hit_shape(spec['leap_hit'])
        validate_hit_observations(spec.get('leap_hit_observations',[]))
    # Only a fixed, explicitly supplied path of general main actions or the
    # reviewed Qiongjiu basic attack or bounded inline Tololo attacks can bypass
    # the exhaustive node estimate. Separate extra slots are still excluded.
    selected_general = single_selected_path and all(
        isinstance(r,dict) and isinstance(r.get('actions'),list) and all(
            isinstance(a,dict) and 'extra_action' not in a
            and ('dedicated' not in a or (isinstance(a['dedicated'],dict) and
                 a['dedicated'].get('event')=='qiongjiu_attack' and a['dedicated'].get('skill_id')==10270101))
            for a in r['actions']) for r in prepared)
    template_limit = MAX_SELECTED_TEMPLATES if selected_general else MAX_TEMPLATES
    for idx, row in enumerate(prepared):
        _shape(row, ('actions', 'action_count', 'before'))
        actions = row['actions']
        if not isinstance(actions, list) or not 1 <= len(actions) <= template_limit:
            raise ValueError(f'턴별 1~{template_limit} 행동 템플릿 필요')
        horizon = _int(row['action_count'], 1, 6, '턴별 주 행동 수')
        names, general = set(), []
        for a in actions:
            if not isinstance(a, dict):
                raise ValueError('행동 형식 오류')
            name = a.get('id')
            if not isinstance(name, str) or not 1 <= len(name) <= 64 or name in names:
                raise ValueError('턴 내 고유 행동 ID 필요')
            names.add(name)
            u = _int(a.get('unit_id'), 1, 1000000, '행동 인형')
            if u not in roster:
                raise ValueError('등록 인형 행동 필요')
            if 'springfield_cycle' in a:
                _shape(a, ('id','unit_id','candidate','events','springfield_cycle','springfield_followup'))
                sf.validate_cycle_flags(a['springfield_cycle'])
                if roster[u]['doll_id']!=1047:
                    raise ValueError('스프링필드 전용 추가 행동 필요')
                primary = {k:v for k,v in a.items() if k not in ('springfield_cycle','springfield_followup')}
                follow = a['springfield_followup']
                _prepare_templates([follow])
                allowed = sf.cycle_skills(roster[u]['rank'], a['springfield_cycle'])
                if (follow['unit_id']!=u or any(c['candidate']['skill_id'] not in allowed for c in (primary,follow))
                        or not any(b.get('unit_id')==u and b.get('candidate')==follow['candidate'] and b.get('events')==follow['events'] for b in actions if isinstance(b,dict) and 'springfield_cycle' in b)
                        or any(e['event'] not in ('confirmed_hit','observe_active','tololo_water_stack','qiongjiu_support_if_available',sf.OVERFLOW_SELECT) for c in (primary,follow) for e in c['events'])):
                    raise ValueError('동일 인형의 선언된 추가 행동 및 검토 효과 필요')
                general.append(primary)
                continue
            if 'daiyan_action_start' in a:
                _shape(a, ('id','unit_id','candidate','events','daiyan_action_start'))
                if a['daiyan_action_start'] is not True or roster[u]['doll_id']!=1032 or not isinstance(a['events'],list) or any(not isinstance(e,dict) or (e.get('event')=='daiyan_stack_event' and (not isinstance(e.get('stack_event'),dict) or e['stack_event'].get('event')=='confirmed_action_start')) for e in a['events']):
                    raise ValueError('대연 전용 행동 시작 중복 금지')
                general.append({k:v for k,v in a.items() if k!='daiyan_action_start'})
                continue
            if 'mechty_dream' in a:
                _shape(a, ('id','unit_id','candidate','events','mechty_dream') + tuple(k for k in ('mechty_followup','grenade_support') if k in a))
                cfg = a['mechty_dream']
                if not isinstance(cfg,dict):
                    raise ValueError('미슈티 꿈 연구 설정 필요')
                _shape(cfg, ('initial_remaining','assume_three_turn_dream','assume_immediate_normal_cost_followup','assume_omit_other_dream_night_effects') + tuple(k for k in ('assume_sweet_sleep_additive_excluded_from_operands','assume_high_rank_fixed_and_basic_bonus_excluded','fixed_reference_attack','assume_dream_basic_gain_and_crit_excluded','assume_guardian_peritya_in_range_and_additive_excluded','assume_sleepwalking_night_followup') if k in cfg))
                _int(cfg['initial_remaining'],0,3,'꿈 잔여 턴')
                rank = roster[u]['rank']
                if roster[u]['doll_id']!=1051 or any(v is not True for k,v in cfg.items() if k.startswith('assume_')) or dream_configs.setdefault(u,cfg)!=cfg:
                    raise ValueError('미슈티 꿈 연구 설정 불일치')
                combined = cfg.get('assume_sleepwalking_night_followup') is True
                if combined and (cfg['initial_remaining'] or any(k in cfg for k in ('assume_sweet_sleep_additive_excluded_from_operands','assume_dream_basic_gain_and_crit_excluded','assume_high_rank_fixed_and_basic_bonus_excluded','fixed_reference_attack'))):
                    raise ValueError('몽유 밤 병용은 별도 꿈/꿀잠 보너스 제외 필요')
                high = cfg.get('assume_high_rank_fixed_and_basic_bonus_excluded') is True
                if high != (rank>=4 and not combined) or high != ('fixed_reference_attack' in cfg):
                    raise ValueError('4~6돌 고정 피해 및 다음 일반공격 가설과 참조 공격력 필요')
                if high:
                    _int(cfg['fixed_reference_attack'],1,10**9,'고정 피해 참조 공격력')
                if 'grenade_support' in a:
                    if not combined or 'mechty_followup' in a:
                        raise ValueError('몽유 후속 직접 공격만 유탄 지원 가능')
                    validate_grenade_support(a,u)
                _prepare_templates([{k:v for k,v in a.items() if k not in ('mechty_dream','mechty_followup','grenade_support')}])
                sid = a['candidate']['skill_id']
                dream_sid = DREAM_CAST[0 if rank==0 else 1 if rank<5 else 2]
                burst_sid = 10510501 if rank<4 else 10510502
                night_sid = 10510701 if rank<3 else 10510702
                if combined and sid==dream_sid:
                    raise ValueError('몽유 유지 중 꿈 진입 미지원')
                if sid not in (10510101,burst_sid,dream_sid,night_sid) or (sid in (dream_sid,night_sid) and a['events']) or ('mechty_followup' in a)!=(sid==night_sid):
                    raise ValueError('미슈티 꿈/밤/공격 템플릿 불일치')
                if sid in (10510101,burst_sid):
                    direct=[e for e in a['events'] if e['event']=='confirmed_hit']
                    if len(direct)!=1 or any(e['event'] not in ('confirmed_hit',ROSTER_SUPPORT_EVENT,'qiongjiu_support_if_available') for e in a['events']):
                        raise ValueError('미슈티 꿈 연구는 단일 직접 타격과 검토 지원만 허용')
                    hit=direct[0]['hit']
                    if high and _number(hit['other_effects']['fixed_damage'],'기존 고정 피해')!=0:
                        raise ValueError('미슈티 고정 피해 중복 입력 금지')
                    variant='mechty_dream_variant_id' in hit['selection']
                    if variant and (sid!=10510101 or cfg.get('assume_dream_basic_gain_and_crit_excluded') is not True or hit['selection']['mechty_dream_variant_id']!=10510102):
                        raise ValueError('꿈 일반공격 명시 가설 필요')
                    if hit['attack_type']!=('area' if sid==burst_sid else 'single') or hit['element']!=('acid' if sid==burst_sid or variant else 'physical'):
                        raise ValueError('미슈티 꿈 연구 타격 유형/속성 불일치')
                if sid==night_sid:
                    follow=a['mechty_followup']
                    _prepare_templates([{k:v for k,v in follow.items() if k!='grenade_support'}])
                    if 'grenade_support' in follow:
                        validate_grenade_support(follow,u)
                    direct=[e for e in follow['events'] if e['event']=='confirmed_hit']
                    fsid=follow['candidate']['skill_id']
                    if not any({k:v for k,v in b.items() if k!='mechty_dream'}==follow for b in actions if isinstance(b,dict) and b.get('id')==follow['id'] and 'mechty_followup' not in b) or follow['unit_id']!=u or len(direct)!=1:
                        raise ValueError('미슈티 동일 인형 후속 공격 필요')
                    variant=fsid==10510101 and direct[0]['hit']['selection'].get('mechty_dream_variant_id')==10510102 and cfg.get('assume_dream_basic_gain_and_crit_excluded') is True
                    support_event='qiongjiu_support_if_available' if variant else ROSTER_SUPPORT_EVENT
                    if not (variant or fsid==burst_sid) or any(e['event'] not in ('confirmed_hit',support_event) for e in follow['events']):
                        raise ValueError('미슈티 밤 후속 드림 버스트 또는 꿈 일반공격 및 검토 지원 필요')
                general.append({k:v for k,v in a.items() if k not in ('mechty_dream','mechty_followup','grenade_support')})
                continue
            if 'extra_action' in a:
                if a['extra_action'] is not True or 'dedicated' in a or 'tololo_attacks' in a or roster[u]['doll_id'] in DEDICATED:
                    raise ValueError('일반 인형의 명시 추가 행동 템플릿 필요')
                if not isinstance(a.get('candidate'),dict) or 'replacement' in a['candidate']:
                    raise ValueError('추가 행동은 일반 직접 시전만 지원')
                general.append({k:v for k,v in a.items() if k!='extra_action'})
                continue
            if 'dedicated' in a:
                _shape(a, ('id', 'unit_id', 'dedicated'))
                spec = a['dedicated']
                if not isinstance(spec, dict):
                    raise ValueError('인형 전용 행동 형식 필요')
                kind = spec.get('event')
                fields = {'qiongjiu_ultimate': ('full_potential',), 'lainie_summon': (),
                          'qiongjiu_attack': ('hit',)}
                if not isinstance(kind,str) or kind not in fields:
                    raise ValueError('검토된 전용 행동 필요')
                optional_fields = tuple(k for k in ('hit_observations','followups') if kind=='qiongjiu_attack' and k in spec)
                _shape(spec, ('event', 'skill_id', 'other_requirements_confirmed') + fields[kind] + optional_fields)
                validate_hit_observations(spec.get('hit_observations',[]))
                did, rank = roster[u]['doll_id'], roster[u]['rank']
                allowed = {r['skill_id'] for r in _rank_catalog()[0][did, rank]}
                sid = _int(spec['skill_id'], 1, 1000000000, '전용 스킬')
                if sid not in allowed:
                    raise ValueError('현재 돌파 전용 스킬 필요')
                other = spec['other_requirements_confirmed']
                if other is not None and type(other) is not bool:
                    raise ValueError('기타 행동 조건 true/false/null 필요')
                if kind == 'lainie_summon':
                    if did != 1058 or sid not in SUMMON_REPLAY:
                        raise ValueError('레이니 소환 스킬 필요')
                elif did != 1027:
                    raise ValueError('경구 전용 행동 필요')
                elif kind == 'qiongjiu_ultimate':
                    if sid not in SUPPORT_REPLAY['ultimate_ids'] or type(spec['full_potential']) is not bool:
                        raise ValueError('경구 결전기 및 최대 지수 확인 필요')
                else:
                    h = spec['hit']
                    validate_hit_shape(h)
                    if sid not in (10270101, 10270501, 10270502) or h['attacker_id'] != u or h['selection'] != {'rank':rank,'skill_id':sid}:
                        raise ValueError('경구 검토 직접 공격 필요')
                    followups = spec.get('followups', [])
                    if not isinstance(followups,list) or len(followups)>12:
                        raise ValueError('경구 후속 관측 목록 필요')
                    seen = set()
                    for f in followups:
                        if not isinstance(f,dict) or f.get('event') not in OBSERVED_FOLLOWUP_EVENTS:
                            raise ValueError('경구 직접 공격의 관측 콜백 필요')
                        recipient = _validate_observed_followup(f,u,roster)
                        if f['event'] not in INDEPENDENT_FOLLOWUP_EVENTS:
                            if recipient in seen:
                                raise ValueError('동일 원인 후속 공격 중복 금지')
                            seen.add(recipient)
                continue
            if 'tololo_attacks' not in a:
                if 'grenade_support' in a:
                    validate_grenade_support(a,u)
                    general.append({k:v for k,v in a.items() if k!='grenade_support'})
                else:
                    general.append(a)
                continue
            _shape(a, ('id','unit_id','tololo_attacks'))
            if roster[u]['doll_id'] != 1025:
                raise ValueError('토로로 전용 행동 필요')
            attacks = a['tololo_attacks']
            if not isinstance(attacks,list) or not 1 <= len(attacks) <= 1+MAX_EXTRA_ATTACKS:
                raise ValueError('토로로 주 공격 1개와 추가 공격 최대 3개 필요')
            for attack in attacks:
                _shape(attack, ('hit','own_buff_count','weakness_hit','target_killed','other_confirmed_gain','other_requirements_confirmed','followups') + (('hit_observations',) if 'hit_observations' in attack else ()))
                validate_hit_observations(attack.get('hit_observations',[]))
                h = attack['hit']
                validate_hit_shape(h)
                _shape(h['selection'],('rank','skill_id'))
                if h['attacker_id'] != u or h['selection']['rank'] != roster[u]['rank'] or h['selection']['skill_id'] not in ATTACK_SKILLS:
                    raise ValueError('토로로 동일 인형 및 검토 스킬 필요')
                other = attack['other_requirements_confirmed']
                if other is not None and type(other) is not bool:
                    raise ValueError('기타 행동 조건 true/false/null 필요')
                followups = attack['followups']
                if not isinstance(followups,list) or len(followups)>12:
                    raise ValueError('토로로 후속 이벤트 목록 필요')
                seen = set()
                for f in followups:
                    if not isinstance(f,dict) or f.get('event') not in ('qiongjiu_support_if_available','tololo_water_stack',TALIS_SUPPORT,*OBSERVED_FOLLOWUP_EVENTS):
                        raise ValueError('토로로 후속 지원/탁류 스택/관측 콜백만 지원')
                    if f['event'] in OBSERVED_FOLLOWUP_EVENTS:
                        _validate_observed_followup(f,u,roster)
                        if f['event'] in INDEPENDENT_FOLLOWUP_EVENTS:
                            continue
                    else:
                        _shape(f, ('event','unit_id','in_range','hit') + (('hit_observations',) if 'hit_observations' in f else ()) if f['event']=='qiongjiu_support_if_available' else ('event','unit_id'))
                    validate_hit_observations(f.get('hit_observations',[]))
                    recipient = _int(f['unit_id'],1,1000000,'연계 인형')
                    identity = ('observed_callback' if f['event'] in OBSERVED_FOLLOWUP_EVENTS else f['event'],recipient)
                    if recipient == u or recipient not in roster or identity in seen:
                        raise ValueError('다른 등록 인형 및 중복 없는 후속 이벤트 필요')
                    seen.add(identity)
        if general:
            _prepare_templates(general, max_templates=template_limit)
        main_units = {a['unit_id'] for a in actions if not a.get('extra_action')}
        extras = [a for a in actions if a.get('extra_action')]
        if extras:
            if any(a['unit_id'] not in main_units for a in extras):
                raise ValueError('추가 행동에는 동일 인형의 주 행동 템플릿 필요')
            ways = _count_extra_paths(actions,horizon,parents,declared_nodes)
            if not ways[horizon]:
                raise ValueError('턴별 주/추가 행동 수를 충족하는 경로 필요')
        else:
            if len(main_units) < horizon:
                raise ValueError('턴별 행동 수 이상의 서로 다른 인형 필요')
            # Legacy distinct-unit path count.
            counts = [len(list(g)) for _,g in groupby(sorted(actions,key=lambda a:a['unit_id']),key=lambda a:a['unit_id'])]
            ways = [1]+[0]*horizon
            for count in counts:
                for d in range(horizon,0,-1):
                    ways[d] += ways[d-1]*count*d
        declared_nodes += parents*sum(ways[1:])
        parents *= ways[horizon]
        if declared_nodes > MAX_NODES and not selected_general:
            raise ValueError(f'다중 턴 탐색 최대 {MAX_NODES}노드; 후보 또는 턴 축소 필요')
        before = row['before']
        if not isinstance(before,list) or len(before)>32 or (idx==0 and before):
            raise ValueError('첫 턴은 기존 시작 상태 사용; 다음 턴 경계 이벤트 최대 32개')
        seen = set()
        for e in before:
            if not isinstance(e,dict):
                raise ValueError('턴 경계 이벤트 필요')
            kind = e.get('event')
            if kind == 'cooldown_tick':
                _shape(e, ('event','unit_id','skill_id'))
                unit = _int(e['unit_id'],1,1000000,'인형')
                if unit not in roster:
                    raise ValueError('등록 쿨타임 인형 필요')
                key = (kind,unit,_int(e['skill_id'],1,1000000000,'스킬'))
            elif kind == 'cooldown_tick_batch':
                _shape(e, ('event','unit_id','skill_ids'))
                unit = _int(e['unit_id'],1,1000000,'인형')
                ids = e['skill_ids']
                if unit not in roster or not isinstance(ids,list) or not 1 <= len(ids) <= 32:
                    raise ValueError('등록 인형 및 쿨타임 목록 1~32개 필요')
                keys = {('cooldown_tick',unit,_int(sid,1,1000000000,'스킬')) for sid in ids}
                if len(keys) != len(ids) or keys & seen:
                    raise ValueError('같은 턴 경계의 중복 경과 금지')
                seen.update(keys)
                continue
            elif kind == 'external_gain':
                _shape(e, ('event','unit_id','points'))
                unit = _int(e['unit_id'],1,1000000,'인형')
                if unit not in roster:
                    raise ValueError('등록 지수 인형 필요')
                _int(e['points'],1,64,'확인된 별도 지수 획득량')
                key = (kind,unit)
            elif kind in ('buff_tick','buff_tick_if_active'):
                _shape(e, ('event','recipient_id','buff_id'))
                key = ('buff_tick',_int(e['recipient_id'],1,1000000,'수신자'),_int(e['buff_id'],1,1000000000,'버프'))
            elif kind == 'confirmed_duration_batch':
                _shape(e, ('event','buffs'))
                keys = {('buff_tick',*key) for key,_,_ in validate_duration_batch(e['buffs'])}
                if keys & seen:
                    raise ValueError('같은 턴 경계의 중복 경과 금지')
                seen.update(keys)
                continue
            elif kind == 'lainie_upkeep':
                _shape(e, ('event','unit_id','round','observed_remaining_if_shortfall'))
                unit = _int(e['unit_id'],1,1000000,'레이니')
                if roster.get(unit,{}).get('doll_id') != 1058:
                    raise ValueError('레이니 유지 대상 필요')
                _int(e['round'],1,1000000,'확인 전체턴 번호')
                if e['observed_remaining_if_shortfall'] is not None:
                    _int(e['observed_remaining_if_shortfall'],0,64,'부족 시 잔여 지수')
                key = (kind,unit)
            elif kind == 'equipment_tick':
                _shape(e, ('event','unit_id','transition'))
                unit = _int(e['unit_id'],1,1000000,'장비 인형')
                if unit not in roster or e['transition'] not in {v[0]+'_tick' for v in _TIMERS.values()}:
                    raise ValueError('검토된 장비 지속시간 경과 필요')
                key = (kind,unit,e['transition'])
            elif kind in SEARCH_SURVIVAL_EVENTS:
                validate_search_survival(e, roster=roster)
                # Sequential observed changes may legitimately share a target.
                # The live ledger validates each prior value and instance identity.
                continue
            elif kind == 'remolding_tick':
                _shape(e, ('event','unit_id'))
                unit = _int(e['unit_id'],1,1000000,'리몰딩 인형')
                if unit not in roster:
                    raise ValueError('등록 리몰딩 인형 필요')
                key = (kind,unit)
            else:
                raise ValueError('명시적 지수/쿨타임/버프/장비/리몰딩/소환 유지/생존 관측 경계만 지원')
            if key in seen:
                raise ValueError('같은 턴 경계의 중복 경과 금지')
            seen.add(key)
    if any(('mechty_dream' in a)!=(a['unit_id'] in dream_configs) or 'mechty_followup' in a and 'mechty_dream' not in a for r in prepared for a in r['actions']):
        raise ValueError('미슈티 꿈 연구는 모든 턴의 행동에 동일 설정 필요')
    return prepared,declared_nodes,parents


def expand_action_library(rounds, action_library):
    """Expand explicit round references, with no inferred action or observation."""
    if action_library is None:
        return rounds
    if not isinstance(action_library, list) or not 1 <= len(action_library) <= MAX_TEMPLATES:
        raise ValueError('공통 행동 목록 1~24개 필요')
    library = {}
    for item in action_library:
        name = item.get('id') if isinstance(item, dict) else None
        if not isinstance(name, str) or not 1 <= len(name) <= 64 or name in library:
            raise ValueError('공통 행동의 고유 ID 필요')
        library[name] = item
    if not isinstance(rounds, list) or not 1 <= len(rounds) <= MAX_ROUNDS:
        raise ValueError('1~4턴 탐색 계획 필요')
    result = []
    used = set()
    for row in rounds:
        _shape(row, ('action_ids', 'action_count', 'before'))
        ids = row['action_ids']
        if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_TEMPLATES
                or any(not isinstance(name, str) or name not in library for name in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('턴별 공통 행동 ID 참조 필요')
        used.update(ids)
        result.append(dict(actions=[deepcopy(library[name]) for name in ids],
                           action_count=row['action_count'], before=deepcopy(row['before'])))
    if used != set(library):
        raise ValueError('사용하지 않은 공통 행동 정의 금지')
    return result


def _prepare_search_plan(rounds, roster, library, selected_only):
    return _prepare_rounds(expand_action_library(rounds, library), roster,
                           single_selected_path=selected_only)


@team_replay_scope()
def search_team_rounds(*, revision, members, model, tololo_initial, events, rounds, collect_callback_objective=False, selected_path=None, action_library=None, selected_path_only=False, _replay_memo=None):
    """Rank only completed plans of the same declared round/action horizon."""
    if type(selected_path_only) is not bool or (selected_path_only and (selected_path is None or collect_callback_objective)):
        raise ValueError('선택 경로 전용 재생은 명시 경로 및 일반 피해 비교 필요')
    if type(collect_callback_objective) is not bool:
        raise ValueError('후속 공격 비교 옵션 true/false 필요')
    prefix = deepcopy(events)
    list(_events(prefix))
    if any(persona_research_event(row) for row in prefix):
        raise ValueError('미모델 레이니 직접 타격의 순위 탐색 미지원 (분신 및 앨바 반격 관측 포함)')
    base = dict(revision=revision,members=deepcopy(members),model=model,tololo_initial=deepcopy(tololo_initial))
    replay_calls, readiness_queries, max_replay_events = 0, 0, 0
    def replay(stream):
        nonlocal replay_calls, max_replay_events
        replay_calls += 1
        max_replay_events = max(max_replay_events, len(stream))
        if _replay_memo is not None:
            return _replay_memo.replay(replay_team_sequence, base, stream)
        return replay_team_sequence(**base,events=stream)
    baseline = replay(prefix)
    if collect_callback_objective and (baseline['hits'] or baseline['observed_callback_attacks'] or baseline['observed_summon_attacks']):
        raise ValueError('후속 공격 비교는 첫 공격 전 상태 필요')
    first_turn = _turn(baseline)
    if not first_turn or _pending(baseline):
        raise ValueError('완료된 후속 행동 및 확인된 첫 턴 시작 상태 필요')
    roster = {m['unit_id']:m for m in members}
    plans, declared_nodes, declared_orders = (
        _replay_memo.prepare(_prepare_search_plan, rounds, roster, action_library, selected_path_only)
        if _replay_memo is not None else _prepare_search_plan(rounds, roster, action_library, selected_path_only))
    dream_units = {a['unit_id'] for p in plans for a in p['actions'] if 'mechty_dream' in a}
    guardian_units = {a['unit_id']:a['mechty_dream'] for p in plans for a in p['actions']
                      if a.get('mechty_dream',{}).get('assume_guardian_peritya_in_range_and_additive_excluded') is True}
    if len(guardian_units)>1:
        raise ValueError('꿈속 수호자 복수 제공자 연구 미지원')
    combined_units = {a['unit_id'] for p in plans for a in p['actions'] if a.get('mechty_dream',{}).get('assume_sleepwalking_night_followup') is True}
    if combined_units != {e['unit_id'] for e in prefix if e['event']=='mechty_nominal_sleepwalking_turn_start' and e.get('assume_sleepwalking_night_followup') is True}:
        raise ValueError('몽유 밤 병용 시작 상태와 행동 설정 불일치')
    if any(e['event']=='team_resource_start' and e['unit_id'] in dream_units and set(e['key_ids']) & ({205103,205104,901051} if e['unit_id'] in combined_units else {205103,205104,901051,921051}) for e in prefix):
        raise ValueError('미슈티 꿈 연구의 키 변형 미지원')
    if selected_path is not None:
        if not isinstance(selected_path, list) or len(selected_path) != sum(p['action_count'] for p in plans):
            raise ValueError('완료된 전체 행동 경로 필요')
        offset = 0
        for idx, plan in enumerate(plans):
            used = set()
            for item in selected_path[offset:offset+plan['action_count']]:
                _shape(item, ('turn','action_id','unit_id'))
                u = _int(item['unit_id'],1,1000000,'선택 경로 인형')
                action = next((a for a in plan['actions'] if a['id']==item['action_id'] and a['unit_id']==u),None)
                if (type(item['turn']) is not int or item['turn'] != first_turn+idx or action is None
                        or not _can_select(action,used,plan['actions'])):
                    raise ValueError('선택 행동 경로가 계획과 불일치')
                used.add(action['id'])
            offset += plan['action_count']
    rows, leaves = [], []

    def unit_damage(state):
        with localcontext() as ctx:
            ctx.prec = 256
            totals = {u:dict(before=Decimal(0),after=Decimal(0),hits=0) for u in roster}
            for hit in state['hits']:
                row = totals[hit['attacker_id']]
                row['hits'] += 1
                for side in ('before','after'):
                    row[side] += hit[side]['expected_damage']
            for tick in state['klukai_nominal_acid_ticks']+state['mechty_nominal_grenade_events']+state['klukai_nominal_toxic_bursts']:
                for side in ('before','after'):
                    totals[tick['unit_id']][side] += tick.get('before_damage',tick['assumed_damage']) if side=='before' else tick['assumed_damage']
        return totals

    initial_unit_damage = unit_damage(baseline)

    def append(stream, *items):
        if len(stream)+len(items)>TEAM_EVENT_LIMIT or (stream[-1]['occurrence'] if stream else 0)+len(items)>1000000:
            # Budget exhaustion is a global error, not an invalid candidate.
            raise OverflowError(f'다중 턴 경로의 {TEAM_EVENT_LIMIT} 이벤트/발생 번호 상한 초과')
        n = stream[-1]['occurrence'] if stream else 0
        return stream+[dict(deepcopy(e),occurrence=n+i) for i,e in enumerate(items,1)]

    def append_followups(stream, followups, trigger):
        for f in followups:
            item = {k:v for k,v in f.items() if k!='hit_observations'}
            if f['event'] not in INDEPENDENT_FOLLOWUP_EVENTS:
                item['trigger_hit'] = trigger
            stream = append(stream,item)
            n = stream[-1]['occurrence']
            stream = append(stream,*compile_hit_observations(f.get('hit_observations',[]),n,f['unit_id'],n,
                          optional=f['event'] in OPTIONAL_HITS))
        return stream

    def dream_state(stream, unit, config):
        expiry = first_turn + config['initial_remaining']
        turn = first_turn
        sleep_expiry, stacks = first_turn, 0
        basic_expiry = first_turn
        guardian_expiry = first_turn
        rank = roster[unit]['rank']
        cap, duration, _, scalar = MECHTY_BUFF_RULES[105107011 if rank<3 else 105107021]
        enabled = config.get('assume_sweet_sleep_additive_excluded_from_operands') is True
        for event in stream[len(prefix):]:
            if event['event']=='confirmed_turn_start':
                turn = event['turn']
                if turn>=sleep_expiry:
                    stacks=0
            elif event['event']=='team_resource_event' and event.get('unit_id')==unit:
                receipt = event['receipt']
                if receipt['event']=='confirmed_skill_cast':
                    sid=receipt['skill_id']
                    if sid in DREAM_CAST:
                        expiry = turn+3
                    elif rank>=4 and sid==10510502 and turn<expiry:
                        basic_expiry=turn+2
                    elif sid==10510101:
                        basic_expiry=turn
                    elif sid in (10510701,10510702) and (turn<expiry or config.get('assume_sleepwalking_night_followup') is True):
                        guardian_expiry=turn+MECHTY_BUFF_RULES[105107][1]
                        if enabled:
                            stacks=min(cap,stacks+(1 if rank<3 else 2))
                            sleep_expiry=turn+duration
        return dict(remaining=max(0,expiry-turn),sweet_sleep_stacks=stacks,
                    sweet_sleep_remaining=max(0,sleep_expiry-turn),sweet_sleep_damage_percent=stacks*scalar//10,
                    next_basic_bonus_remaining=max(0,basic_expiry-turn),
                    **({'guardian_peritya_remaining':max(0,guardian_expiry-turn)}
                       if config.get('assume_guardian_peritya_in_range_and_additive_excluded') is True else {}))

    def apply_dream_damage(action, dream, config):
        result=deepcopy(action)
        sid=action['candidate']['skill_id']
        bonus=dream['sweet_sleep_damage_percent']
        if sid==10510101 and dream['next_basic_bonus_remaining']:
            bonus+=100
        fixed=config['fixed_reference_attack']//2 if sid==10510502 and dream['remaining'] else 0
        for e in result['events']:
            if e['event']=='confirmed_hit':
                effects=e['hit']['other_effects']
                with localcontext() as ctx:
                    ctx.prec=256
                    if bonus:
                        effects['damage_bonus_percent']=str(_number(effects['damage_bonus_percent'],'기존 피해 보너스')+bonus)
                    if fixed:
                        effects['fixed_damage']=fixed
                    if 'mechty_dream_variant_id' in e['hit']['selection'] and e['hit']['selection']['rank']>=1:
                        effects['crit_rate_bonus_pp']=str(_number(effects['crit_rate_bonus_pp'],'기존 치명률 보너스')+30)
        return result

    def step(stream,state,a,row):
        nonlocal readiness_queries
        u = a['unit_id']
        if 'springfield_cycle' in a:
            cfg = a['springfield_cycle']
            if u not in state['team_resource_states'] or state['team_resource_states'][u]['point_cap']<4:
                raise ValueError('스프링필드 추가 행동 지수 원장 필요')
            primary = {k:v for k,v in a.items() if k not in ('springfield_cycle','springfield_followup')}
            cycle_key = (_replay_memo.inactive_cycle_key(base,stream,primary,cfg)
                         if _replay_memo is not None else None)
            initial_length = len(stream)
            if cycle_key is not None:
                suffix = _replay_memo.inactive_cycle_get(cycle_key)
                if suffix is not None:
                    stream = stream + suffix
                    state = replay(stream)
                    end = state['trace'][-1]
                    if end['event'] != sf.CYCLE_END or end['extra_action_granted']:
                        raise RuntimeError('스프링필드 미발동 재사용 불일치')
                    row['springfield_cycle_receipt'] = dict(actions=[deepcopy(end)],actual_application_confirmed=False)
                    return stream,state,'replayed'
            receipts = []
            for i, cast in enumerate((primary,a['springfield_followup'])):
                stream,state,status = step(stream,state,cast,row)
                if status!='replayed':
                    return stream,state,status
                cast_id = max(n for n,c in state['team_resource_casts'].items() if c['unit_id']==u)
                stream = append(stream,dict(event=sf.CYCLE_END,unit_id=u,cast_occurrence=cast_id,hypothesis=cfg,
                    **({'extra_action_grant_occurrence':receipts[-1]['occurrence']} if i else {})))
                state = replay(stream)
                end = state['trace'][-1]
                receipts.append(deepcopy(end))
                row['springfield_cycle_receipt'] = dict(actions=receipts,actual_application_confirmed=False)
                if not end['extra_action_granted']:
                    if i==0 and cycle_key is not None:
                        _replay_memo.inactive_cycle_store(cycle_key,stream[initial_length:])
                    return stream,state,'replayed'
                if i:
                    return stream,state,'unfinished_followup'
            raise RuntimeError('스프링필드 추가 행동 상태 오류')
        if 'mechty_dream' in a:
            cfg=a['mechty_dream']
            before=dream_state(stream,u,cfg)
            left=before['remaining']
            sid=a['candidate']['skill_id']
            variant = sid==10510101 and any(e['event']=='confirmed_hit' and 'mechty_dream_variant_id' in e['hit']['selection'] for e in a['events'])
            if (sid in DREAM_CAST and left) or (sid==10510101 and variant!=bool(left)) or ('mechty_followup' in a and not left and u not in combined_units):
                row['readiness']=dict(reason='mechty_dream_state',remaining=left,skill_id=sid)
                return None,None,'blocked'
            primary={k:v for k,v in a.items() if k not in ('mechty_dream','mechty_followup')}
            actual_skills=[]
            nominal_gain=applied_gain=fixed_damage=basic_bonus=crit_bonus=0
            for cast in (primary,a.get('mechty_followup')):
                if cast is None:
                    continue
                current=dream_state(stream,u,cfg)
                csid=cast['candidate']['skill_id']
                cv=csid==10510101 and any(e['event']=='confirmed_hit' and 'mechty_dream_variant_id' in e['hit']['selection'] for e in cast['events'])
                actual_skills.append(10510102 if cv else csid)
                stream,state,status=step(stream,state,apply_dream_damage(cast,current,cfg),row)
                if status!='replayed':
                    return stream,state,status
                if csid==10510502 and current['remaining']:
                    fixed_damage=cfg['fixed_reference_attack']//2
                if csid==10510101 and current['next_basic_bonus_remaining']:
                    basic_bonus=100
                if cv:
                    crit_bonus=30 if roster[u]['rank']>=1 else 0
                    nominal_gain=2 if roster[u]['rank']>=5 else 1
                    previous_points=state['team_resource_states'][u]['remaining_points']
                    stream=append(stream,dict(event='team_resource_event',unit_id=u,receipt=dict(event='confirmed_external_gain',points=nominal_gain)))
                    state=replay(stream)
                    applied_gain=state['team_resource_states'][u]['remaining_points']-previous_points
            row['mechty_dream_receipt']=dict(before=before,after=dream_state(stream,u,cfg),
                followup_skill_id=actual_skills[1] if len(actual_skills)>1 else None,
                actual_skill_id=actual_skills[0],nominal_basic_gain=nominal_gain,applied_basic_gain=applied_gain,
                nominal_fixed_damage=fixed_damage,applied_next_basic_bonus_percent=basic_bonus,applied_dream_crit_bonus_pp=crit_bonus,
                actual_activation_confirmed=False)
            return stream,state,status
        acid = bool(state['klukai_nominal_acid_states'])
        if acid:
            stream = append(stream,dict(event='klukai_nominal_acid_action_start',unit_id=u))
        if 'dedicated' in a:
            spec = a['dedicated']
            if state['ally_survival_states'].get(u,{}).get('hp') == 0:
                return None,None,'blocked'
            other = spec['other_requirements_confirmed']
            if other is not True:
                return None,None,'blocked' if other is False else 'unknown'
            kind = spec['event']
            if kind == 'lainie_summon':
                current = state['lainie_states'].get(u)
                if current is None:
                    return None,None,'unknown'
                if current['summon_present']:
                    return None,None,'blocked'
            if kind == 'qiongjiu_attack':
                stream = append(stream,dict(event='confirmed_hit',hit=spec['hit']))
                n = stream[-1]['occurrence']
                stream = append(stream,*[ {k:v for k,v in row.items() if k!='occurrence'} for row in compile_hit_observations(spec.get('hit_observations',[]),n,u,n)])
                stream = append_followups(stream,spec.get('followups',[]),n)
            else:
                stream = append(stream,dict(unit_id=u,**{k:v for k,v in spec.items() if k!='other_requirements_confirmed'}))
            if acid:
                stream = append(stream,dict(event='klukai_nominal_acid_action_end',unit_id=u))
            state = replay(stream)
            return stream,state,'unfinished_followup' if _pending(state) else 'replayed'
        if 'tololo_attacks' in a:
            if acid:
                raise ValueError('강산 연구 토로로 추가 행동 미지원')
            if state['ally_survival_states'].get(u,{}).get('hp') == 0:
                return None,None,'blocked'
            if u not in state['tololo_states']:
                return None,None,'unknown'
            if state['tololo_states'][u]['extra_action_pending']:
                raise ValueError('토로로 이전 추가 행동 대기 중')
            for i, entry in enumerate(a['tololo_attacks']):
                if i and not state['tololo_states'][u]['extra_action_pending']:
                    break
                if entry['other_requirements_confirmed'] is not True:
                    return None, None, 'blocked' if entry['other_requirements_confirmed'] is False else 'unknown'
                if not cooldown_ready(state['tololo_states'][u],entry['hit']['selection']['skill_id']):
                    return None,None,'blocked'
                stream = append(stream,dict(event='tololo_action_start',unit_id=u,extra_action=bool(i)),
                    dict(event='tololo_attack',unit_id=u,**{k:v for k,v in entry.items() if k not in ('other_requirements_confirmed','followups','hit_observations')}))
                trigger = stream[-1]['occurrence']
                stream = append(stream,*[{k:v for k,v in row.items() if k!='occurrence'} for row in
                    compile_hit_observations(entry.get('hit_observations',[]),trigger,u,trigger)])
                stream = append_followups(stream,entry['followups'],trigger)
                state = replay(stream)
            return stream,state,'unfinished_followup' if _pending(state) else 'replayed'
        grant = None
        if a.get('extra_action'):
            candidates = eligible_grants(state,u,a['candidate']['skill_id'],_turn(state))
            if len(candidates)!=1:
                row['extra_action_readiness'] = dict(eligible_grant_occurrences=candidates,
                    reason='missing_observed_grant' if not candidates else 'ambiguous_observed_grant')
                return None,None,'blocked' if not candidates else 'unknown'
            grant = candidates[0]
        if a.get('daiyan_action_start'):
            if u not in state['daiyan_states'] or u not in state['team_resource_states']:
                raise ValueError('대연 스택 및 지수 초기화 필요')
            stream = append(stream,dict(event='daiyan_stack_event',unit_id=u,stack_event=dict(event='confirmed_action_start')),
                            dict(event='team_resource_event',unit_id=u,receipt=dict(event='confirmed_external_gain',points=1)))
            state = replay(stream)
        review = dict(event='team_action_review',unit_id=u,candidate_inputs=[a['candidate']])
        queried_stream = append(stream,review)
        readiness_queries += 1
        queried = review_from_replayed_state(queried_stream[-1],members,state)
        candidate = next(r for r in queried['candidates'] if r['skill_id']==a['candidate']['skill_id'])
        if candidate['status'] != 'receipt_ready':
            row['readiness'] = deepcopy(candidate)
            return None,None,candidate['status']
        stream = append(queried_stream,dict(event='team_resource_event',unit_id=u,receipt=candidate['receipt_preview'],
                    **({'chain_extra_action_grant':grant} if grant is not None else {})))
        cast_occurrence = stream[-1]['occurrence']
        tail = bind_cast_spend_all(_compile_tail(a,cast_occurrence), u, candidate)
        for event in tail:
            if event['event']==ROSTER_SUPPORT_EVENT:
                for source,cfg in guardian_units.items():
                    if dream_state(stream,source,cfg)['guardian_peritya_remaining']:
                        event['mechty_guardian_source']=source
        stream = append(stream,*tail)
        sleeping = state['mechty_nominal_sleepwalking_states'].get(u,{}).get('sleepwalking_active',True)
        if sleeping and 'grenades' in state['mechty_nominal_sleepwalking_states'].get(u,{}) and not (u in combined_units and a['candidate']['skill_id'] in (10510701,10510702)):
            stream = append(stream,dict(event='mechty_nominal_grenade_action_end',unit_id=u,cast_occurrence=cast_occurrence))
            if 'grenade_support' in a:
                active = state['mechty_nominal_sleepwalking_states'][u]
                if active['grenades'].get('assume_area_grenade_triggers_support') is not True:
                    raise ValueError('유탄 지원 명시 가설 필요')
                trigger = stream[-1]['occurrence']
                first = active['grenades']['first_kind']
                for idx in range(1,active['sweet_sleep_stacks']+1):
                    if (idx%2==1)!=(first=='area'):
                        continue
                    spec = deepcopy(a['grenade_support'])
                    observations = spec.pop('hit_observations',[])
                    leap_observations = spec.pop('leap_hit_observations',[])
                    for source,cfg in guardian_units.items():
                        if dream_state(stream,source,cfg)['guardian_peritya_remaining']:
                            spec['mechty_guardian_source']=source
                    stream = append(stream,dict(event=ROSTER_SUPPORT_EVENT,trigger_hit=trigger,reviewed_grenade_index=idx,**spec))
                    n = stream[-1]['occurrence']
                    rows = compile_hit_observations(observations,n,spec['unit_id'],n,optional=True)
                    if 'leap_hit' in spec:
                        for item in rows:
                            item['skill_id']=spec['hit']['selection']['skill_id']
                    stream = append(stream,*rows)
                    if 'leap_hit' in spec:
                        rows = compile_hit_observations(leap_observations,n,spec['unit_id'],stream[-1]['occurrence'],optional=True)
                        for item in rows:
                            item['skill_id']=spec['leap_hit']['selection']['skill_id']
                        stream = append(stream,*rows)
        elif 'grenade_support' in a and sleeping:
            raise ValueError('유탄 없는 행동의 지원 미지원')
        if acid:
            stream = append(stream,dict(event='klukai_nominal_acid_action_end',unit_id=u))
        state = replay(stream)
        actual = next(r for r in state['team_action_reviews'][-1]['candidates'] if r['skill_id']==a['candidate']['skill_id'])
        if actual != candidate:
            raise RuntimeError('시전 후보 스냅샷과 재생 결과 불일치')
        return stream,state,'unfinished_followup' if _pending(state) else 'replayed'

    def boundary(stream,state,index):
        # A declared round boundary advances one turn. No implicit cooldown or
        # buff clocks: only individually listed confirmations are replayed.
        # Upkeep belongs to the completed round, before the next turn begins.
        for e in plans[index]['before']:
            if e['event']=='lainie_upkeep':
                stream = append(stream,dict(e,event='lainie_round_end'))
        stream = append(stream,dict(event='confirmed_turn_start',turn=first_turn+index))
        active_keys = {(r['recipient_id'],b['buff_id']) for r in state['team_active_buffs'] for b in r['active_buffs']}
        for e in plans[index]['before']:
            if e['event']=='lainie_upkeep':
                continue
            if e['event']=='equipment_tick':
                stream = append(stream,dict(e,event='team_equipment_state_event'))
                continue
            if e['event']=='remolding_tick':
                stream = append(stream,dict(e,event='team_remolding_event',trigger='full_turn_elapsed',confirmed_eligible=True))
                continue
            if e['event']=='cooldown_tick':
                stream = append(stream,dict(event='team_resource_event',unit_id=e['unit_id'],receipt=dict(
                    event='confirmed_cooldown_elapsed',skill_id=e['skill_id'],units=1)))
            elif e['event']=='cooldown_tick_batch':
                for sid in e['skill_ids']:
                    stream = append(stream,dict(event='team_resource_event',unit_id=e['unit_id'],receipt=dict(
                        event='confirmed_cooldown_elapsed',skill_id=sid,units=1)))
            elif e['event']=='external_gain':
                stream = append(stream,dict(event='team_resource_event',unit_id=e['unit_id'],receipt=dict(
                    event='confirmed_external_gain',points=e['points'])))
            elif e['event']=='confirmed_duration_batch' or e['event'] in SEARCH_SURVIVAL_EVENTS:
                stream = append(stream,e)
            else:
                if e['event']=='buff_tick_if_active':
                    # Each recipient/buff is ticked at most once per boundary.
                    # Other boundary events cannot add or remove this buff.
                    if (e['recipient_id'],e['buff_id']) not in active_keys:
                        continue
                stream = append(stream,dict(event='confirmed_duration_tick',recipient_id=e['recipient_id'],buff_id=e['buff_id']))
        for e in prefix:
            if e['event']=='mechty_nominal_sleepwalking_turn_start':
                stream=append(stream,{k:v for k,v in e.items() if k!='occurrence'})
        return stream,replay(stream)

    def walk(index,used,stream,state,path):
        plan = plans[index]
        for a in plan['actions']:
            if not _can_select(a,used,plan['actions']):
                continue
            lineage = path+[dict(turn=first_turn+index,action_id=a['id'],unit_id=a['unit_id'])]
            if selected_path_only and lineage != selected_path[:len(lineage)]:
                continue
            row = dict(path=lineage, status=None)
            rows.append(row)
            try:
                new_stream,new_state,status = step(stream,state,a,row)
                row['status']=status
                if status!='replayed':
                    continue
                with localcontext() as ctx:
                    ctx.prec=256
                    row['modeled_delta'] = {}
                    for side, grenade_key in (('before','nominal_mechty_grenade_before_total'),('after','nominal_mechty_grenade_total')):
                        row['modeled_delta'][side] = (new_state['expected_total'][side]-baseline['expected_total'][side]
                            +new_state['nominal_acid_tick_total']-baseline['nominal_acid_tick_total']
                            +new_state['nominal_toxic_burst_before_total' if side=='before' else 'nominal_toxic_burst_total']
                            -baseline['nominal_toxic_burst_before_total' if side=='before' else 'nominal_toxic_burst_total']
                            +new_state[grenade_key]-baseline[grenade_key])
                    row['nominal_vector_fixed_delta']=new_state['vector_nominal_fixed_total']-baseline['vector_nominal_fixed_total']
                    current_unit_damage = unit_damage(new_state)
                    row['unit_damage_delta']={u:{key:values[key]-initial_unit_damage[u][key] for key in ('before','after','hits')}
                                              for u,values in current_unit_damage.items()}
                row['equipment_coverage'] = {u: dict(hits=0, confirmed=0) for u in roster}
                for hit in new_state['hits'][len(baseline['hits']):]:
                    coverage = row['equipment_coverage'][hit['attacker_id']]
                    coverage['hits'] += 1
                    coverage['confirmed'] += int('equipment_receipt' in hit)
                row['snapshot']=dict(event_count=len(new_stream),turn=_turn(new_state),hit_count=len(new_state['hits']),
                    mechty_sleepwalking=deepcopy(new_state['mechty_nominal_sleepwalking_states']),
                    mechty_grenades=deepcopy(new_state['mechty_nominal_grenade_events']),
                    mechty_dream={a['unit_id']:dream_state(new_stream,a['unit_id'],a['mechty_dream']) for a in plans[0]['actions'] if 'mechty_dream' in a},
                    observed_attack_damage_summary=new_state['observed_attack_damage_summary'],
                    status_callback_forecasts=new_state['status_callback_forecasts'],
                    predicted_status_damage_summary=new_state['predicted_status_damage_summary'],
                    derived_resource_links={i:r for i,r in new_state['team_resource_hit_links'].items() if 'derived_evidence' in r},
                    derived_resource_gain_links=new_state['team_resource_gain_links'],
                    dispatch_links=new_state['team_resource_dispatch_links'],
                    opcode13_links=new_state['team_resource_opcode13_links'],
                    chain_gauge_changes=new_state['team_observed_chain_gauge_changes'],
                    chain_transition_observations=new_state['chain_transition_observations'],
                    chain_action_observations=new_state['chain_action_observations'],
                    chain_extra_action_grants=new_state['chain_extra_action_grants'],
                    chain_extra_action_uses=new_state['chain_extra_action_uses'],
                    chain_dispatch_observations=[r['chain_effect_reference'] for r in new_state['trace'] if r.get('chain_effect_reference',{}).get('opcode')==24],
                    observed_summon_states=new_state['observed_summon_states'],
                    summon_basis_component_receipts=new_state['summon_basis_component_receipts'],
                    enemy_hit_receipts=new_state['enemy_hit_receipts'],
                    resources={u:dict(points=s['remaining_points'],cooldowns=s['cooldowns']) for u,s in new_state['team_resource_states'].items()},
                    **({'daiyan':{u:{k:s[k] for k in ('ordinary','permanent','nominal_point_gain')} for u,s in new_state['daiyan_states'].items()}} if new_state['daiyan_states'] else {}),
                    tololo={u:dict(points=s['points'],stacks=s['stacks'],extra_action_pending=s['extra_action_pending'], **({'cooldowns':deepcopy(s['cooldowns'])} if 'cooldowns' in s else {})) for u,s in new_state['tololo_states'].items()},
                    qiongjiu={u:dict(used=s['used'],limit=s['limit']) for u,s in new_state['qiongjiu_states'].items()},
                    peritya=deepcopy(new_state['peritya_support_states']),
                    klukai_counter=deepcopy(new_state['klukai_nominal_counter_states']),
                    klukai_counter_events=deepcopy(new_state['klukai_nominal_counter_events']),
                    klukai_acid=deepcopy(new_state['klukai_nominal_acid_states']),
                    klukai_acid_events=deepcopy(new_state['klukai_nominal_acid_events']),
                    klukai_toxic_events=deepcopy(new_state['klukai_nominal_toxic_events']),
                    klukai_toxic_bursts=deepcopy(new_state['klukai_nominal_toxic_bursts']),
                    klukai_acid_ticks=deepcopy(new_state['klukai_nominal_acid_ticks']),
                    lainie={u:dict(points=s['points'],summon_present=s['summon_present'],upkeep=s['upkeep']) for u,s in new_state['lainie_states'].items()},
                    survival=new_state['ally_survival_states'], stability=new_state['stability_states'],
                    enemy_survival_states=new_state['enemy_survival_states'], enemy_state_freshness=new_state['enemy_state_freshness'],
                    active_buffs=new_state['team_active_buffs'],
                    extra_slot_effect_receipts=new_state['extra_slot_effect_receipts'],
                    key_predicate_receipts=derived_key_hit_receipts(new_state['hits']),
                    equipment_timers={u:s['timers'] for u,s in new_state['team_equipment_states'].items()},
                    remolding_cleanse_ticks={u:s['cleanse_buff_remaining'] for u,s in new_state['team_dynamic_remolding_states'].items()})
                row['snapshot'].update(survival_observation_snapshot(new_state))
                if collect_callback_objective:
                    row['callback_objective'] = _callback_leaf(new_state, row['modeled_delta']['after'], roster)
                next_used=used|{a['id']}
                if len(next_used)<plan['action_count']:
                    walk(index,next_used,new_stream,new_state,lineage)
                elif index+1<len(plans):
                    try:
                        next_stream,next_state=boundary(new_stream,new_state,index+1)
                    except ValueError as exc:
                        row['boundary_error']=dict(next_turn=first_turn+index+1,error=str(exc))
                        continue
                    walk(index+1,set(),next_stream,next_state,lineage)
                else:
                    leaves.append((row,new_stream))
            except ValueError as exc:
                row.update(status='invalid_branch',error=str(exc))
    try:
        walk(0,set(),prefix,baseline,[])
    except OverflowError as exc:
        raise ValueError(str(exc)) from exc
    ranked=sorted(leaves,key=lambda pair:pair[0]['modeled_delta']['after'],reverse=True)
    best=[(r,stream) for r,stream in ranked if r['modeled_delta']['after']==ranked[0][0]['modeled_delta']['after']]
    optional = {}
    if collect_callback_objective:
        optional['callback_objective'] = _callback_best(rows, leaves)
    if selected_path_only:
        optional['search_scope'] = 'selected_path_only'
    if selected_path is not None:
        selected = next(((r,stream) for r,stream in leaves if r['path']==selected_path), None)
        optional['selected_path'] = dict(status='replayed' if selected else 'not_ranked',
                                         path=deepcopy(selected_path),
                                         replay_events=deepcopy(selected[1]) if selected else None,
                                         modeled_delta=deepcopy(selected[0]['modeled_delta']) if selected else None)
    return dict(**optional, declared_nodes=declared_nodes,declared_orders=declared_orders,visited_nodes=len(rows),ranked_orders=len(ranked),
                event_limit=TEAM_EVENT_LIMIT, max_replay_events=max_replay_events, round_count=len(plans),action_count=sum(p['action_count'] for p in plans),branches=rows,
                best_orders=[r['path'] for r,_ in best],
                best_replay_events=deepcopy(best[0][1]) if best else None,
                best_unit_damage_delta=deepcopy(best[0][0]['unit_damage_delta']) if best else None,
                ordered_paths=[r['path'] for r,_ in ranked],
                replay_calls=replay_calls, readiness_queries=readiness_queries,
                boundary_failure_count=sum('boundary_error' in r for r in rows),
                status_counts={status:sum(r['status']==status for r in rows) for status in sorted({r['status'] for r in rows})},
                scope=('Selected path only; no unrestricted ranking. ' if selected_path_only else 'Exhaustive supplied action orders within the declared fixed round horizon. ')+ 'One main action per unit per round; separately marked general extra actions require unique same-turn observed grants and count in the declared horizon. Explicit individual clock ticks, declared duration batches and confirmed targets/conditions only. Tololo extra attacks use provided candidates when pending, no inferred legality. Opt-in nominal acid inter-turn ticks enter the modeled objective; other fixed nominal damage and observed callback/summon damage are separate, not ranked. No automatic game state or optimizer score.')


def _callback_leaf(state, direct, roster):
    callbacks = state['observed_callback_attacks']
    signature = [tuple(r.get(k) for k in ('turn','unit_id','trigger_hit','target_id','buff_id','skill_id')) + (r.get('status'),) for r in callbacks]
    by_unit = dict.fromkeys(roster, Decimal(0))
    excluded_damage = (any('replacement' in r for r in state['team_resource_casts'].values())
                       or any('replacement_reference' in r for r in state['hits'])
                       or state['vector_nominal_fixed_total'] != 0
                       or any(s['nominal_totals']['reflected_fixed_damage'] for s in state['team_dynamic_remolding_states'].values())
                       or any(r['event']=='klukai_cast_result' for r in state['trace']))
    if excluded_damage or state['observed_summon_attacks'] or state['status_callback_forecasts'] or any('modeled_damage' not in r or r.get('typed_callback') or 'buff_id' not in r or 'callback_effect_receipt' in r or 'followup_state_receipt' in r for r in callbacks):
        return dict(status='incomplete', signature=signature)
    with localcontext() as ctx:
        ctx.prec = 256
        for r in callbacks:
            by_unit[r['unit_id']] += r['modeled_damage']['expected_damage']
        total = sum(by_unit.values(), Decimal(0))
        return dict(status='complete', signature=signature, by_unit=by_unit,
                    callback_expected=total, expected_damage=direct+total)


def _callback_best(rows, leaves):
    if (not leaves or any(r['status'] not in ('replayed','blocked') or 'boundary_error' in r for r in rows)
            or any(r['callback_objective']['status']!='complete' for r,_ in leaves)):
        return dict(status='incomplete', best_paths=[], best_replay_events=None)
    best = max(r['callback_objective']['expected_damage'] for r,_ in leaves)
    winners = [(r,stream) for r,stream in leaves if r['callback_objective']['expected_damage']==best]
    return dict(status='complete', best_expected_damage=best, best_paths=[r['path'] for r,_ in winners],
                best_replay_events=deepcopy(winners[0][1]))
