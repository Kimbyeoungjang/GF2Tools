"""Bounded roster-to-action search for reusable, explicitly reviewed templates.

This is a partial direct-hit/buff research objective, not the game AI or a
full combat score. No missing template or failed replay is scored as zero.
"""
from copy import deepcopy
from collections import Counter
from decimal import Decimal, localcontext
from math import comb, factorial, prod
from itertools import islice

from .receipts import _int, _shape
from .registry import BY_DOLL
from .team_sequence import HIT_FIELDS, SEQUENCE_MODEL
from .team_action_effects import validate_hit_observations
from .team_round_search import search_team_rounds, MAX_SELECTED_TEMPLATES
from .team_replay_memo import TeamReplayMemo, _freeze, _snapshot_bytes
from . import buff_damage
from .damage import _SelectionMemo, _use_search_selection
from .team_account import prepare_account_round_input
from .sentinel_makiatto import SKILL_CRITICAL_CHAINS
from .sentinel_qiongjiu import SUPPORT_REPLAY
from .roster_tololo import validate_tololo, compile_tololo
from .roster_daiyan import validate_daiyan, compile_daiyan
from . import roster_springfield as sf
from . import roster_nikketa as nk
from .sentinel_klukai import SKILL_RECAST_ELIGIBILITY
from .peritya_support import ROSTER_SUPPORT_EVENT, nominal_support_skill
from .acid_schedule_nominal import AREA
from .mechty_area import DREAM_CAST
from .mechty_grenade import configure_roster_grenades
from ..combat_key_effects import REVISION
from ..combat_replay_limits import TEAM_EVENT_LIMIT
from ..panel_calculation import VALIDATED_PANEL_REFERENCE

_MAX_TEAMS = 32
_HIT_TEMPLATE_FIELDS = set(HIT_FIELDS) - {'attacker_id', 'target_id', 'target_base_defense', 'cover_multiplier'}
_BUFF_FIELDS = ('event', 'skill_id', 'source_skill_id', 'command_index', 'buff_id',
                'recipient_doll_id', 'observed_stacks', 'remaining_confirmed_ticks')


def _ids(values, label):
    if (not isinstance(values, list) or any(type(d) is not int or not 1 <= d <= 1000000 for d in values)
            or len(set(values)) != len(values)):
        raise ValueError(f'{label}: 중복 없는 인형 ID 목록 필요')
    return set(values)


_DIRECT_EVENTS = frozenset(('confirmed_hit', 'makiatto_first_hit', 'makiatto_second_hit', 'klukai_drift_primary'))


def _reviewed_hit(event, rank, sid, account, *, dream_basic=False, daiyan_affine=False):
    _shape(event, ('event', 'hit') + (('hit_observations',) if 'hit_observations' in event else ()))
    observations = event.get('hit_observations', [])
    validate_hit_observations(observations)
    if any(o['event'] != 'team_key_hit' for o in observations) or (account and not observations):
        raise ValueError('계정 타격은 장착 키 효과의 명시 확인 필요 (다른 관측은 미지원)')
    h = event['hit']
    _shape(h, _HIT_TEMPLATE_FIELDS)
    expected = dict(rank=rank,skill_id=sid)
    if dream_basic:
        expected['mechty_dream_variant_id']=10510102
    if daiyan_affine:
        counts = h['selection'].get('source_buff_counts')
        _shape(counts, ('103209094',))
        _int(counts['103209094'],0,64,'대연 확인 원시 인자')
        expected['source_buff_counts'] = counts
    _shape(h['selection'], expected)
    if h['selection'] != expected:
        raise ValueError('타격 돌파/스킬과 템플릿 불일치')
    if (h['panel'] is None) != account:
        raise ValueError('계정은 계산 패널만, 합성은 명시 패널만 사용')


def _template(row, account):
    _shape(row, ('doll_id', 'rank', 'resource', 'actions') + tuple(k for k in ('qiongjiu_support','peritya_support','klukai_counter','mechty_dream','mechty_sleepwalking','mechty_rank6_passive','tololo','daiyan',sf.FIELD,sf.TALIS_FIELD,sf.OVERFLOW_FIELD,sf.CYCLE_FIELD,nk.FIELD) if k in row))
    did = _int(row['doll_id'], 1, 1000000, '인형 ID')
    if did not in BY_DOLL:
        raise ValueError('지원 인형 모듈 필요')
    rank = _int(row['rank'], 0, 6, '돌파')
    if any(k in row for k in (sf.FIELD,sf.TALIS_FIELD,sf.OVERFLOW_FIELD,sf.CYCLE_FIELD)) and did != 1047:
        raise ValueError('스프링필드 전용 설정 필요')
    if nk.FIELD in row and did != 1055:
        raise ValueError('니키타 전용 설정 필요')
    if did == 1025:
        return validate_tololo(row, rank, account, _reviewed_hit)
    if 'daiyan' in row:
        if did != 1032:
            raise ValueError('대연 전용 설정 필요')
        return validate_daiyan(row,rank,account,_reviewed_hit)
    if 'tololo' in row:
        raise ValueError('토로로 전용 설정 필요')
    resource = row['resource']
    if did == 1027:
        if resource is not None:
            raise ValueError('경구 기본 공격 전용 경로는 일반 지수 등록 금지')
    else:
        _shape(resource, ('initial_points', 'point_cap', 'initial_cooldowns') + (() if account else ('key_ids',)))
    global_research = False
    if 'klukai_counter' in row:
        cfg = row['klukai_counter']
        _shape(cfg, ('initial_counter','assume_positive_hits') + (('strong_acid',) if 'strong_acid' in cfg else ()))
        if did!=1052 or cfg['assume_positive_hits'] is not True:
            raise ValueError('클루카이 명목 누적 및 양의 피해 가설 필요')
        _int(cfg['initial_counter'],0,2,'초기 누적')
        if 'strong_acid' in cfg:
            acid = cfg['strong_acid']
            from .acid_matrix_target_modifiers import configure_roster_acid
            global_research = 'global_research' in configure_roster_acid(acid,rank)
        if rank==6 and not global_research:
            raise ValueError('6돌 누적 연구는 명시 전역 가설 필요')
        if not account and 205205 in resource['key_ids']:
            raise ValueError('좁은 결전기 키 변형 미지원')
    if 'qiongjiu_support' in row:
        if did != 1027:
            raise ValueError('경구 전용 지원 설정 필요')
        support = row['qiongjiu_support']
        _shape(support, ('eligible_source_skill_ids', 'confirmed_in_range', 'hit') +
               (('hit_observations',) if 'hit_observations' in support else ()))
        ids = support['eligible_source_skill_ids']
        if (not isinstance(ids, list) or not ids or len(ids)>128 or
                any(type(i) is not int or not 1<=i<=10**9 for i in ids) or len(set(ids))!=len(ids)
                or support['confirmed_in_range'] is not True):
            raise ValueError('고유 지원 원인 스킬 목록 및 사거리 확인 필요')
        _reviewed_hit(dict(event='confirmed_hit', **{k:v for k,v in support.items() if k in ('hit','hit_observations')}),
                      rank, SUPPORT_REPLAY['attack_skill_id'], account)
        if support['hit']['attack_type'] != 'single':
            raise ValueError('경구 단일 지원 피해 필요')
    if 'peritya_support' in row:
        if did != 1021:
            raise ValueError('페리티아 전용 지원 설정 필요')
        support = row['peritya_support']
        _shape(support, ('eligible_source_skill_ids','confirmed_in_range','moved_before','remaining_movement','hit') + tuple(k for k in ('hit_observations','leap_hit','leap_hit_observations','leap_gain','leap_movement_bonus_percent','reviewed_additional_area_skill_ids','assume_recast_triggers_support') if k in support))
        if 'assume_recast_triggers_support' in support and support['assume_recast_triggers_support'] is not True:
            raise ValueError('재시전 지원 명시 가설은 true만 허용')
        leap = 'leap_hit' in support
        if (not account and leap != (921021 in resource['key_ids'])) or (not leap and any(k in support for k in ('leap_hit_observations','leap_gain','leap_movement_bonus_percent'))):
            raise ValueError('도약키 장착과 도약 지원 입력 일치 필요')
        ids = support['eligible_source_skill_ids']
        additional = support.get('reviewed_additional_area_skill_ids',[])
        if (not isinstance(additional,list) or any(type(i) is not int or not 1<=i<=10**9 or i in AREA for i in additional) or len(set(additional))!=len(additional) or not isinstance(ids,list) or not set(additional)<=set(i for i in ids if type(i) is int)):
            raise ValueError('추가 범위 스킬은 별도 검토 및 지원 원인 목록 포함 필요')
        if (not isinstance(ids,list) or not ids or len(ids)>128 or any(type(i) is not int or i not in AREA and i not in additional for i in ids) or len(set(ids))!=len(ids) or support['confirmed_in_range'] is not True or type(support['moved_before']) is not bool):
            raise ValueError('확인된 범위 스킬 및 지원 사거리/이동 조건 필요')
        _int(support['remaining_movement'],0,64,'잔여 이동력')
        _reviewed_hit(dict(event='confirmed_hit',**{k:v for k,v in support.items() if k in ('hit','hit_observations')}),rank,nominal_support_skill(rank,False,1),account)
        if support['hit']['attack_type']!='single' or support['hit']['element']!='physical':
            raise ValueError('일반 지원 단일 물리 피해 필요')
        if leap:
            _int(support.get('leap_gain'),0,64,'도약 지원의 명시 지수 획득')
            _int(support.get('leap_movement_bonus_percent'),0,min(support['remaining_movement'],3)*10,'도약 지원의 명시 이동 피해 증가')
            _reviewed_hit(dict(event='confirmed_hit',hit=support['leap_hit'], **({'hit_observations':support['leap_hit_observations']} if 'leap_hit_observations' in support else {})),rank,nominal_support_skill(rank,True,3),account)
            if support['leap_hit']['attack_type']!='area' or support['leap_hit']['element']!='acid':
                raise ValueError('도약 지원 범위 산성 피해 필요')
    dream = row.get('mechty_dream')
    if 'mechty_dream' in row:
        if not isinstance(dream,dict):
            raise ValueError('미슈티 꿈 연구 설정 필요')
        _shape(dream, ('initial_remaining','assume_three_turn_dream','assume_immediate_normal_cost_followup','assume_omit_other_dream_night_effects') + tuple(k for k in ('assume_sweet_sleep_additive_excluded_from_operands','assume_high_rank_fixed_and_basic_bonus_excluded','fixed_reference_attack','assume_dream_basic_gain_and_crit_excluded','assume_guardian_peritya_in_range_and_additive_excluded','assume_sleepwalking_night_followup') if k in dream))
        if did != 1051 or any(v is not True for k,v in dream.items() if k.startswith('assume_')):
            raise ValueError('미슈티 꿈/밤 추가 행동의 명시 연구 가설 필요')
        _int(dream['initial_remaining'],0,3,'꿈 잔여 턴')
        combined = dream.get('assume_sleepwalking_night_followup') is True
        if combined and ('mechty_sleepwalking' not in row or dream['initial_remaining'] or any(k in dream for k in ('assume_sweet_sleep_additive_excluded_from_operands','assume_dream_basic_gain_and_crit_excluded','assume_high_rank_fixed_and_basic_bonus_excluded','fixed_reference_attack'))):
            raise ValueError('몽유 밤 병용은 별도 꿈/꿀잠 보너스 제외 필요')
        high = dream.get('assume_high_rank_fixed_and_basic_bonus_excluded') is True
        if high != (rank>=4 and not combined) or high != ('fixed_reference_attack' in dream):
            raise ValueError('4~6돌 고정 피해 및 다음 일반공격 가설과 참조 공격력 필요')
        if high:
            _int(dream['fixed_reference_attack'],1,10**9,'고정 피해 참조 공격력')
        if not account and set(resource['key_ids']) & ({205103,205104,901051} if combined else {205103,205104,901051,921051}):
            raise ValueError('미슈티 키 변형 연구 미지원')
    if 'mechty_sleepwalking' in row:
        cfg = row['mechty_sleepwalking']
        if not isinstance(cfg,dict):
            raise ValueError('몽유 연구 설정 필요')
        _shape(cfg, ('assume_active_through_horizon','assume_turn_start_after_resource_gain',
                     'assume_additive_bonuses_excluded','assume_omit_action_end_effects') + (tuple(k for k in ('grenades','assume_sleepwalking_night_followup','awaken_turn') if k in cfg)))
        if 'awaken_turn' in cfg:
            _int(cfg['awaken_turn'],1,4,'각성 턴')
            if cfg['assume_active_through_horizon'] is not False or dream is not None:
                raise ValueError('예약 각성은 독립 몽유 연구 및 유지 가설 해제 필요')
        elif cfg['assume_active_through_horizon'] is not True:
            raise ValueError('몽유 유지 또는 예약 각성 필요')
        if 'grenades' in cfg:
            configure_roster_grenades(cfg['grenades'])
        if (did!=1051 or (dream is not None)!= (cfg.get('assume_sleepwalking_night_followup') is True) or (dream is not None and dream.get('assume_sleepwalking_night_followup') is not True) or cfg['assume_omit_action_end_effects'] is not ('grenades' not in cfg)
                or any(v is not True for k,v in cfg.items() if k.startswith('assume_') and k not in ('assume_omit_action_end_effects','assume_active_through_horizon'))):
            raise ValueError('몽유 전용 명시 연구 가설 및 꿈/밤 병용 제외 필요')
        if not account and (921051 not in resource['key_ids'] or set(resource['key_ids']) & {205103,205104,901051}):
            raise ValueError('몽유 도약키 장착 및 기타 변형 키 제외 필요')
    if 'mechty_rank6_passive' in row:
        cfg = row['mechty_rank6_passive']
        _shape(cfg, ('assume_patch_mode_and_team_buff_active','assume_additive_bonuses_excluded'))
        if did != 1051 or rank != 6 or any(v is not True for v in cfg.values()):
            raise ValueError('미슈티 6돌 패치 모드/아군 버프 명시 가설 필요')
        grenades = row.get('mechty_sleepwalking',{}).get('grenades')
        if grenades is not None and 'panel_formula' not in grenades:
            raise ValueError('6돌 패시브와 유탄 병용은 패널 공식 필요')
    actions = row['actions']
    if not isinstance(actions, list) or not 1 <= len(actions) <= (6 if dream and dream.get('assume_dream_basic_gain_and_crit_excluded') is True else 4):
        raise ValueError('인형별 행동 후보 1~4개 (꿈 일반공격 선택 시 6개) 필요')
    toxic_cast = 'cast_research' in row.get('klukai_counter',{}).get('strong_acid',{}).get('toxic_lifecycle',{})
    if toxic_cast and not any(isinstance(a,dict) and isinstance(a.get('candidate'),dict) and a['candidate'].get('skill_id')==(10520703 if rank>=5 else 10520702) for a in actions):
        raise ValueError('독성 연구의 현재 돌파 시전 후보 필요')
    if global_research and not any(isinstance(a,dict) and 'klukai_drift' in a and isinstance(a.get('candidate'),dict) and a['candidate'].get('skill_id')==10520403 for a in actions):
        raise ValueError('6돌 전역 연구의 기본 결전기 후보 필요')
    names = set()
    drift_boss = None
    for a in actions:
        _shape(a, ('id', 'candidate', 'events') + tuple(k for k in ('klukai_drift','mechty_followup_id') if k in a))
        name = a['id']
        if not isinstance(name, str) or not 1 <= len(name) <= 48 or name in names:
            raise ValueError('인형별 고유 행동 이름 필요')
        names.add(name)
        _shape(a['candidate'], ('skill_id', 'spent_points', 'cooldown_on_use', 'other_requirements_confirmed'))
        if a['candidate']['other_requirements_confirmed'] is not True:
            raise ValueError('템플릿의 명시 시전 조건 확인 필요')
        if not isinstance(a['events'], list) or not 0 <= len(a['events']) <= 16:
            raise ValueError('명시 타격/버프 이벤트 1~16개 필요')
        drift = a.get('klukai_drift')
        sid = _int(a['candidate']['skill_id'], 1, 10**9, '행동 스킬')
        if toxic_cast and sid in (10520701,10520702,10520703):
            if (sid!=(10520703 if rank>=5 else 10520702) or len(a['events'])!=1 or
                    not isinstance(a['events'][0],dict) or a['events'][0].get('event')!='confirmed_hit' or
                    not isinstance(a['events'][0].get('hit'),dict) or a['events'][0]['hit'].get('element')!='acid' or
                    a['events'][0]['hit'].get('attack_type')!='area' or a['events'][0]['hit'].get('component_index')!=0):
                raise ValueError('독성 시전은 현재 돌파의 단일 범위 산성 직접 타격 필요')
        if global_research and sid==10520403 and drift is None:
            raise ValueError('6돌 결전기는 전역 연구의 최초/재시전 경로 필요')
        if 'klukai_drift' in a:
            if did != 1052 or (rank == 6 and not global_research) or type(sid) is not int or sid != (10520401 if rank < 3 else 10520402 if rank < 6 else 10520403):
                raise ValueError('클루카이 검토 기본 결전기 및 명시 6돌 가설 필요')
            _shape(drift, ('boss_hit', 'assume_no_extra_cost', 'recast_hit'))
            if type(drift['boss_hit']) is not bool or drift['assume_no_extra_cost'] is not True:
                raise ValueError('단일 대상 보스 여부 및 무추가비용 가설 확인 필요')
            if drift_boss is not None and drift_boss != drift['boss_hit']:
                raise ValueError('동일 적의 보스 여부는 행동 후보 간 일치 필요')
            drift_boss = drift['boss_hit']
            if not account and 205205 in resource['key_ids']:
                raise ValueError('좁은 결전기 키 변형 미지원')
            child = SKILL_RECAST_ELIGIBILITY[sid][0]
            recast = drift['recast_hit']
            _reviewed_hit(recast, rank, child, account)
            if recast['event'] != 'klukai_recast_hit_if_available' or recast['hit']['attack_type'] != 'area' or recast['hit']['element'] != 'acid' or type(recast['hit']['component_index']) is not int or recast['hit']['component_index'] != 0:
                raise ValueError('결전기 재시전 자식 범위 산성 타격 필요')
            if len(a['events']) != 1 or not isinstance(a['events'][0],dict) or a['events'][0].get('event') != 'klukai_drift_primary':
                raise ValueError('결전기 최초 타격 한 개만 지원')
        combined_night = dream is not None and dream.get('assume_sleepwalking_night_followup') is True and sid==(10510701 if rank<3 else 10510702)
        if 'mechty_sleepwalking' in row and sid not in (10510101,10510501 if rank<4 else 10510502) and not combined_night:
            raise ValueError('몽유 연구는 검토 기본 공격/드림 버스트만 지원')
        has_effect = False
        for e in a['events']:
            if not isinstance(e, dict) or not isinstance(e.get('event'), str):
                raise ValueError('행동 이벤트 형식 오류')
            if e.get('event') in _DIRECT_EVENTS:
                if e['event'] == 'klukai_drift_primary':
                    if drift is None:
                        raise ValueError('결전기 명시 가설 필요')
                    _reviewed_hit(e, rank, child, account)
                    if e['hit']['attack_type'] != 'area' or e['hit']['element'] != 'acid' or type(e['hit']['component_index']) is not int or e['hit']['component_index'] != 0:
                        raise ValueError('결전기 최초 자식 범위 산성 타격 필요')
                else:
                    marker='mechty_dream_variant_id' in e['hit']['selection']
                    if marker and (dream is None or sid!=10510101 or dream.get('assume_dream_basic_gain_and_crit_excluded') is not True):
                        raise ValueError('꿈 일반공격 명시 가설 필요')
                    _reviewed_hit(e, rank, sid, account, dream_basic=marker)
                has_effect = True
            elif e.get('event') == 'observe_active':
                _shape(e, _BUFF_FIELDS)
                _int(e['recipient_doll_id'], 1, 1000000, '버프 대상 인형')
                has_effect = True
            elif e.get('event') == 'team_resource_cast_hits':
                _shape(e, ('event',))
            else:
                raise ValueError('제대 탐색 미지원 행동 이벤트')
        if 'mechty_sleepwalking' in row and not combined_night:
            if len(a['events'])!=1 or a['events'][0]['event']!='confirmed_hit':
                raise ValueError('몽유 연구는 검토 직접 타격 1개 필요')
            h = a['events'][0]['hit']
            if (h['element'],h['attack_type']) != (('physical','single') if sid==10510101 else ('acid','area')):
                raise ValueError('몽유 직접 타격 속성/유형 불일치')
        if not has_effect and not (sf.TALIS_FIELD in row and sid==sf.talis_skill(rank) and not a['events']) and not (sf.OVERFLOW_FIELD in row and sid==sf.overflow_skill(rank) and not a['events']) and not (dream is not None and sid in (*DREAM_CAST,10510701,10510702) and not a['events']):
            raise ValueError('타격 또는 버프 효과 필요')
        if 'mechty_followup_id' in a and (dream is None or sid != (10510701 if rank<3 else 10510702)):
            raise ValueError('꿈 상태 밤 스킬에만 추가 행동 지정 가능')
        if dream is not None:
            burst_sid = 10510501 if rank<4 else 10510502
            allowed = {10510101,burst_sid,DREAM_CAST[0 if rank==0 else 1 if rank<5 else 2],10510701 if rank<3 else 10510702}
            if sid not in allowed:
                raise ValueError('미슈티 꿈 연구의 검토 기본 스킬만 지원')
            if sid in (*DREAM_CAST,10510701,10510702) and a['events']:
                raise ValueError('꿈/밤의 기타 효과 생략 연구에는 별도 효과 입력 금지')
            if sid in (10510701,10510702) and 'mechty_followup_id' not in a:
                raise ValueError('꿈 상태 밤 스킬의 후속 공격 지정 필요')
            if sid in (10510101,burst_sid):
                if len(a['events'])!=1 or a['events'][0]['event']!='confirmed_hit':
                    raise ValueError('미슈티 꿈 연구는 직접 타격 1개 필요')
                h=a['events'][0]['hit']
                if rank>=4 and h['other_effects']['fixed_damage'] not in (0,'0'):
                    raise ValueError('미슈티 고정 피해 중복 입력 금지')
                if h['attack_type']!=('area' if sid==burst_sid else 'single') or h['element']!=('acid' if sid==burst_sid or 'mechty_dream_variant_id' in h['selection'] else 'physical'):
                    raise ValueError('미슈티 꿈 연구 타격 유형/속성 불일치')
        direct = [e['event'] for e in a['events'] if e['event'] in _DIRECT_EVENTS]
        if did == 1034 and sid in SKILL_CRITICAL_CHAINS:
            expected = ['makiatto_first_hit'] + (['makiatto_second_hit'] if SKILL_CRITICAL_CHAINS[sid][1] else [])
            if direct != expected:
                raise ValueError('마키아토 연속 타격 전체 확인 필요')
        elif drift is None and any(k != 'confirmed_hit' for k in direct):
            raise ValueError('마키아토 전용 스킬만 연속 타격 가능')
        if did == 1027 and (sid != 10270101 or
                type(a['candidate']['spent_points']) is not int or a['candidate']['spent_points'] != 0 or
                type(a['candidate']['cooldown_on_use']) is not int or a['candidate']['cooldown_on_use'] != 0 or
                len(a['events']) != 1 or direct != ['confirmed_hit'] or a['events'][0]['hit']['attack_type'] != 'single'):
            raise ValueError('경구 전용 경로는 확인된 무비용 기본 공격만 지원')
    if dream is not None:
        for shared_sid in (10510101,10510701 if rank<3 else 10510702):
            same = [a['candidate'] for a in actions if a['candidate']['skill_id']==shared_sid]
            if any(a!=same[0] for a in same):
                raise ValueError('같은 기본/밤 스킬은 동일 자원 슬롯 사용')
        for a in actions:
            if 'mechty_followup_id' in a:
                follow = next((b for b in actions if b['id']==a['mechty_followup_id']),None)
                if follow is None or len(follow['events'])!=1 or follow['events'][0].get('event')!='confirmed_hit':
                    raise ValueError('꿈 상태 밤 후속 공격 필요')
                hit=follow['events'][0]['hit']
                fsid=follow['candidate']['skill_id']
                if not (fsid==(10510501 if rank<4 else 10510502) and hit['attack_type']=='area' or fsid==10510101 and hit['selection'].get('mechty_dream_variant_id')==10510102 and hit['attack_type']=='single') or hit['element']!='acid':
                    raise ValueError('꿈 상태 밤 후속 공격은 검토된 드림 버스트 또는 꿈 일반공격 필요')
    if sf.FIELD in row:
        sf.validate_template(row,rank,account)
    if sf.TALIS_FIELD in row:
        sf.validate_talis_template(row,rank,account)
    if sf.OVERFLOW_FIELD in row:
        sf.validate_overflow_template(row,rank,account)
    if sf.CYCLE_FIELD in row:
        sf.validate_cycle_template(row,account)
    if nk.FIELD in row:
        nk.validate_template(row,rank,account)
    return did


def _compile(team, templates, target, turns=1, turn_boundary=None):
    units = {did: u for u, did in enumerate(team, 1)}
    members, events, actions, tololo_initial = [], [], [], []
    talis = templates[1047].get(sf.TALIS_FIELD) if 1047 in units else None
    overflow = templates[1047].get(sf.OVERFLOW_FIELD) if 1047 in units else None
    if overflow and ((sf.MULTI_HEALTH_FIELD not in overflow and set(team)!={1025,1047}) or turns>1 and not turn_boundary['buffs_tick']):
        raise ValueError('넘치는 보살핌 부분 연구는 스프링필드/토로로 고정 제대 및 턴 경과만 지원')
    multi_health = bool(overflow and sf.MULTI_HEALTH_FIELD in overflow)
    if multi_health:
        overflow = deepcopy(overflow)
        panels = overflow[sf.MULTI_HEALTH_FIELD]['recipient_panels']
        selected = [p for p in panels if p['doll_id'] in units]
        if not selected or {p['doll_id'] for p in selected} != set(team)-{1047} or not talis or sf.MULTI_FIELD not in talis:
            raise ValueError('다인 체력은 모든 제대원 패널 및 다인 타리스 설정 필요')
        overflow[sf.MULTI_HEALTH_FIELD]['recipient_panels'] = selected
        if any(templates[d]['resource'] and templates[d]['resource']['key_ids'] for d in team):
            raise ValueError('다인 체력은 키 없는 합성 제대 필요')
    if talis and ((sf.MULTI_FIELD not in talis and not set(team)<= {1025,1047}) or turns>1 and not turn_boundary['buffs_tick']):
        raise ValueError('타리스 부분 연구는 스프링필드/토로로 고정 제대 및 턴 경과만 지원')
    support = templates[1027].get('qiongjiu_support') if 1027 in units else None
    acid_support = templates[1021].get('peritya_support') if 1021 in units else None
    if 1025 in units and acid_support and any(a['candidate']['skill_id'] in acid_support['eligible_source_skill_ids'] for a in templates[1025]['actions']):
        raise ValueError('토로로 단일 타격의 페리티아 범위 지원 미지원')
    for did in team:
        u = units[did]
        row = templates[did]
        members.append(dict(unit_id=u, doll_id=did, rank=row['rank']))
        if did == 1025:
            cfg = row['tololo']
            tololo_initial.append(dict(unit_id=u, initial_points=cfg['initial_points'], initial_stacks=cfg['initial_stacks']))
            if 'cooldown_plan' in cfg:
                if turns>1 and cfg['cooldown_plan']['tick_on_turn_start'] != turn_boundary['cooldowns_tick']:
                    raise ValueError('토로로 쿨타임 턴 경계 설정 불일치')
                tololo_initial[-1]['cooldown_plan'] = deepcopy(cfg['cooldown_plan'])
            if cfg['battle_start']:
                events.append(dict(event='tololo_battle_start', occurrence=100+len(events), unit_id=u))
            compiled_tololo = compile_tololo(row,u,target,support,units.get(1027))
            if talis:
                for a in compiled_tololo:
                    for entry in a['tololo_attacks']:
                        if entry['hit']['element']=='water' and entry['hit']['selection']['skill_id'] in talis['eligible_tololo_skill_ids']:
                            entry['followups'].append(dict(event=sf.TALIS_SUPPORT,unit_id=units[1047]))
            actions.extend(compiled_tololo)
            continue
        if did != 1027:
            events.append(dict(event='team_resource_start', occurrence=100+len(events), unit_id=u, **deepcopy(row['resource'])))
            if sf.TALIS_FIELD in row:
                events.append(dict(event=sf.TALIS_START,occurrence=100+len(events),unit_id=u,target_id=target['target_id'],**deepcopy(talis)))
            if sf.OVERFLOW_FIELD in row:
                events.append(dict(event=sf.OVERFLOW_START, occurrence=100+len(events),unit_id=u,recipient_id=units[overflow[sf.MULTI_HEALTH_FIELD]['recipient_panels'][0]['doll_id']] if multi_health else units[1025],target_id=target['target_id'],**deepcopy(overflow)))
            if sf.FIELD in row:
                if turns > 1 and not turn_boundary['buffs_tick']:
                    raise ValueError('거짓 정보 연구는 턴별 버프 시간 경과 필요')
                events.append(dict(event=sf.START, occurrence=100+len(events), unit_id=u, target_id=target['target_id'], **row[sf.FIELD]))
            if 'daiyan' in row:
                if acid_support and any(a['candidate']['skill_id'] in acid_support['eligible_source_skill_ids'] for a in row['actions']):
                    raise ValueError('대연 단일 타격의 범위 지원 미지원')
                actions.extend(compile_daiyan(row,u,target,support,units.get(1027)))
                continue
            if 'klukai_counter' in row:
                events.append(dict(event='klukai_nominal_counter_start', occurrence=100+len(events), unit_id=u, target_id=target['target_id'], **row['klukai_counter']))
        for a in row['actions']:
            tail = []
            hit_index = 0
            if acid_support and did!=1021 and a['candidate']['skill_id'] in acid_support['eligible_source_skill_ids']:
                direct = [e for e in a['events'] if e['event'] in _DIRECT_EVENTS]
                if len(direct)!=1 or direct[0]['event'] not in ('confirmed_hit','klukai_drift_primary') or direct[0]['hit']['attack_type']!='area':
                    raise ValueError('페리티아 지원 원인은 단일 대상 범위 직접 타격 1회만 지원')
            for e in a['events']:
                if e['event'] in _DIRECT_EVENTS:
                    tail.append(dict(deepcopy(e), hit=dict(deepcopy(e['hit']), attacker_id=u, **target)))
                    if talis and sf.ally_water_eligible(talis,did,row['rank'],e):
                        if sum(x['event'] in _DIRECT_EVENTS for x in a['events']) != 1 or row['resource'] is None or row['resource']['key_ids'] or e.get('hit_observations'):
                            raise ValueError('다인 타리스 지원 원인은 키 없는 단일 직접 시전 타격만 지원')
                        tail.append(dict(event=sf.TALIS_SUPPORT,unit_id=units[1047],trigger_hit_index=hit_index))
                    if (did != 1027 and support and e['hit']['attack_type']=='single' and
                            e['hit']['selection'].get('mechty_dream_variant_id',a['candidate']['skill_id']) in support['eligible_source_skill_ids']):
                        followup = dict(event='qiongjiu_support_if_available', unit_id=units[1027],
                            trigger_hit_index=hit_index, in_range=True,
                            hit=dict(deepcopy(support['hit']), attacker_id=units[1027], **target))
                        if 'hit_observations' in support:
                            followup['hit_observations'] = deepcopy(support['hit_observations'])
                        tail.append(followup)
                    if did!=1021 and acid_support and a['candidate']['skill_id'] in acid_support['eligible_source_skill_ids']:
                        followup = dict(event=ROSTER_SUPPORT_EVENT,unit_id=units[1021],trigger_hit_index=hit_index,in_range=True,
                            moved_before=acid_support['moved_before'],remaining_movement=acid_support['remaining_movement'],
                            hit=dict(deepcopy(acid_support['hit']),attacker_id=units[1021],**target))
                        if 'hit_observations' in acid_support:
                            followup['hit_observations']=deepcopy(acid_support['hit_observations'])
                        if a['candidate']['skill_id'] in acid_support.get('reviewed_additional_area_skill_ids',[]):
                            followup['reviewed_source_area']=True
                        if 'leap_hit' in acid_support:
                            followup.update(leap_gain=acid_support['leap_gain'],leap_movement_bonus_percent=acid_support['leap_movement_bonus_percent'])
                            followup['leap_hit']=dict(deepcopy(acid_support['leap_hit']),attacker_id=units[1021],**target)
                            if 'leap_hit_observations' in acid_support:
                                followup['leap_hit_observations']=deepcopy(acid_support['leap_hit_observations'])
                        tail.append(followup)
                    if 1025 in units and did != 1027 and e['hit']['element']=='water' and e['hit']['selection']['skill_id'] in templates[1025]['tololo']['reviewed_ally_water_skill_ids']:
                        tail.append(dict(event='tololo_water_stack',unit_id=units[1025],trigger_hit_index=hit_index))
                    hit_index += 1
                elif e['event'] == 'observe_active':
                    recipient = e['recipient_doll_id']
                    if recipient in units:
                        tail.append(dict({k: v for k,v in e.items() if k != 'recipient_doll_id'},
                                         recipient_id=units[recipient], source_unit_id=u))
                else:
                    tail.append(deepcopy(e))
            if nk.FIELD in row:
                nk.append_gain(tail,a['candidate']['skill_id'])
            if 'klukai_drift' in a:
                drift = a['klukai_drift']
                tail.append(dict(event='klukai_cast_result', hit_count=1, kill_count=0, boss_hit=drift['boss_hit']))
                child = deepcopy(drift['recast_hit'])
                child['hit'].update(attacker_id=u, **target)
                tail.append(child)
                if acid_support and acid_support.get('assume_recast_triggers_support') is True:
                    primary_support = next((e for e in tail if e['event']==ROSTER_SUPPORT_EVENT), None)
                    if primary_support is not None:
                        followup = deepcopy(primary_support)
                        followup.pop('trigger_hit_index')
                        followup['reviewed_recast_source'] = True
                        tail.append(followup)
                tail.append(dict(event='klukai_recast_end_if_available'))
            # A buff-only cast without a declared present recipient is not a
            # legal candidate by inference. Other declared skills can compete.
            if not any(e['event'] in _DIRECT_EVENTS or e['event']=='observe_active' for e in tail) and not (talis and did==1047 and a['candidate']['skill_id']==sf.talis_skill(row['rank'])) and not (overflow and did==1047 and a['candidate']['skill_id']==sf.overflow_skill(row['rank'])) and not ('mechty_dream' in row and a['candidate']['skill_id'] in (*DREAM_CAST,10510701,10510702)):
                continue
            if did == 1027:
                spec = dict(event='qiongjiu_attack', skill_id=10270101, other_requirements_confirmed=True,
                            hit=tail[0]['hit'])
                if 'hit_observations' in tail[0]:
                    spec['hit_observations'] = tail[0]['hit_observations']
                actions.append(dict(id=f"{did}:{a['id']}", unit_id=u, dedicated=spec))
            else:
                compiled = dict(id=f"{did}:{a['id']}", unit_id=u, candidate=deepcopy(a['candidate']), events=tail)
                if did==1051 and a['candidate']['skill_id'] not in (10510701,10510702) and acid_support and row.get('mechty_sleepwalking',{}).get('grenades',{}).get('assume_area_grenade_triggers_support') is True:
                    followup = dict(unit_id=units[1021],in_range=True,moved_before=acid_support['moved_before'],
                        remaining_movement=acid_support['remaining_movement'],hit=dict(deepcopy(acid_support['hit']),attacker_id=units[1021],**target))
                    for field in ('hit_observations','leap_gain','leap_movement_bonus_percent','leap_hit_observations'):
                        if field in acid_support:
                            followup[field] = deepcopy(acid_support[field])
                    if 'leap_hit' in acid_support:
                        followup['leap_hit'] = dict(deepcopy(acid_support['leap_hit']),attacker_id=units[1021],**target)
                    compiled['grenade_support'] = followup
                actions.append(compiled)
    if multi_health:
        expanded = []
        for a in actions:
            if a['unit_id']==units[1047] and a.get('candidate',{}).get('skill_id')==sf.overflow_skill(templates[1047]['rank']):
                for panel in overflow[sf.MULTI_HEALTH_FIELD]['recipient_panels']:
                    did = panel['doll_id']
                    expanded.append(dict(deepcopy(a), id=f"{a['id']}@{did}", events=[dict(event=sf.OVERFLOW_SELECT, recipient_id=units[did])]))
            else:
                expanded.append(a)
        actions = expanded
    if 1047 in units and sf.CYCLE_FIELD in templates[1047]:
        u = units[1047]
        originals = [a for a in actions if a['unit_id']==u]
        # Each primary/followup pair is a declared path choice. A followup is
        # executed only if the resource ledger actually grants an extra action.
        expanded = []
        for a in originals:
            for j, follow in enumerate(originals):
                expanded.append(dict(deepcopy(a), id=f"{a['id']}~{j}",
                    springfield_cycle=deepcopy(templates[1047][sf.CYCLE_FIELD]),
                    springfield_followup=deepcopy(follow)))
        actions = [a for a in actions if a['unit_id']!=u] + expanded
        if len(actions)>MAX_SELECTED_TEMPLATES:
            raise ValueError(f'스프링필드 추가 행동 확장 후 최대 {MAX_SELECTED_TEMPLATES}개 행동 후보 필요')
    if 1051 in units and 'mechty_dream' in templates[1051]:
        m = templates[1051]
        own = {a['id']:a for a in actions if a['unit_id']==units[1051]}
        for a in m['actions']:
            compiled = own[f"1051:{a['id']}"]
            compiled['mechty_dream'] = deepcopy(m['mechty_dream'])
            if 'mechty_followup_id' in a:
                follow = own[f"1051:{a['mechty_followup_id']}"]
                compiled['mechty_followup'] = deepcopy({k:v for k,v in follow.items() if k!='mechty_dream'})
    if {a['unit_id'] for a in actions} != set(units.values()):
        raise ValueError('모든 제대원에 유효한 행동 후보 필요 (버프 수신 대상 확인)')
    events.append(dict(event='confirmed_turn_start', occurrence=100+len(events), turn=1))
    if 1032 in units and 'daiyan' in templates[1032]:
        cfg=templates[1032]['daiyan']
        events.append(dict(event='daiyan_state_start',occurrence=100+len(events),unit_id=units[1032],ordinary=cfg['ordinary'],permanent=cfg['permanent']))
    if 1051 in units and 'mechty_rank6_passive' in templates[1051]:
        events.append(dict(event='mechty_nominal_rank6_passive_start',occurrence=100+len(events),
                           unit_id=units[1051],**templates[1051]['mechty_rank6_passive']))
    if 1051 in units and 'mechty_sleepwalking' in templates[1051]:
        events.append(dict(event='mechty_nominal_sleepwalking_turn_start',occurrence=100+len(events),
                           unit_id=units[1051],**templates[1051]['mechty_sleepwalking']))
    before = []
    if turns > 1:
        gains = {g['doll_id']: g['points'] for g in turn_boundary['external_gains']}
        if turn_boundary['cooldowns_tick']:
            for did in team:
                if did in (1027,1025):
                    continue
                ids = sorted({a['candidate']['skill_id'] for a in actions if a['unit_id']==units[did]})
                before.append(dict(event='cooldown_tick_batch', unit_id=units[did], skill_ids=ids))
        for did in team:
            if did in gains:
                if did in (1027,1025):
                    raise ValueError('전용 지수 턴 경계 외부 획득 미지원')
                before.append(dict(event='external_gain', unit_id=units[did], points=gains[did]))
        if turn_boundary['buffs_tick']:
            buffs = sorted({(e['recipient_id'], e['buff_id']) for a in actions for e in a.get('events', [])
                            if e['event']=='observe_active'})
            before.extend(dict(event='buff_tick_if_active', recipient_id=u, buff_id=b) for u,b in buffs)
    rounds = [dict(actions=deepcopy(actions), action_count=len(team), before=deepcopy(before) if i else [])
              for i in range(turns)]
    return dict(model=SEQUENCE_MODEL, tololo_initial=tololo_initial, events=events, rounds=rounds), members


def _count(n, k):
    return comb(n, k) if 0 <= k <= n else 0


def _combination_at(values, k, index):
    # Unrank lexicographically; a late page must not replay all earlier tuples.
    chosen = []
    start = 0
    while k:
        for i in range(start, len(values)-k+1):
            block = _count(len(values)-i-1, k-1)
            if index < block:
                chosen.append(values[i])
                start = i+1
                k -= 1
                break
            index -= block
        else:
            raise ValueError('탐색 페이지 범위 초과')
    return chosen


def _combination_index(values, chosen):
    index, start = 0, 0
    for remaining, value in enumerate(chosen):
        position = values.index(value, start)
        for i in range(start, position):
            index += _count(len(values)-i-1, len(chosen)-remaining-1)
        start = position+1
    return index


def _team_neighbors(values, size, index):
    current = _combination_at(values,size,index)
    others = [v for v in values if v not in current]
    # Rotate replaced slots for each incoming doll. All neighbors preserve
    # locked/excluded constraints, since values contains only optional dolls.
    for incoming in others:
        for outgoing in current:
            yield _combination_index(values, sorted((set(current)-{outgoing})|{incoming}))


def _path_at(groups, index):
    """Unrank one skill tuple × permutation without allocating the full space."""
    size = len(groups)
    orders = factorial(size)
    skill_index, order_index = divmod(index, orders)
    selected = []
    for group in reversed(groups):
        skill_index, option = divmod(skill_index, len(group))
        selected.append(group[option])
    selected.reverse()
    if skill_index:
        raise ValueError('행동 경로 인덱스 초과')
    path = []
    for left in range(size, 0, -1):
        position, order_index = divmod(order_index, factorial(left-1))
        a = selected.pop(position)
        path.append(dict(turn=1, action_id=a['id'], unit_id=a['unit_id']))
    return path


def _path_index(groups, path):
    by_unit = {a['unit_id']: a['action_id'] for a in path}
    selected = []
    skill_index = 0
    for group in groups:
        option = next(i for i, a in enumerate(group) if a['id'] == by_unit[a['unit_id']])
        skill_index = skill_index * len(group) + option
        selected.append(group[option]['unit_id'])
    order = 0
    for a in path:
        position = selected.index(a['unit_id'])
        order += position * factorial(len(selected)-1)
        selected.pop(position)
    return skill_index * factorial(len(groups)) + order


def _neighbors(groups, index):
    path = _path_at(groups, index)
    by_unit = {g[0]['unit_id']: g for g in groups}
    # Interleave nearby ordering changes with skill changes so neither class
    # of move consumes the entire small replay budget.
    swaps, replacements = [], []
    for gap in range(1, len(path)):
        for i in range(len(path)-gap):
            j = i+gap
            new = list(path)
            new[i], new[j] = new[j], new[i]
            swaps.append(_path_index(groups, new))
    for i, a in enumerate(path):
        for option in by_unit[a['unit_id']]:
            if option['id'] != a['action_id']:
                new = list(path)
                new[i] = dict(a, action_id=option['id'])
                replacements.append(_path_index(groups, new))
    for i in range(max(len(swaps), len(replacements))):
        if i < len(swaps):
            yield swaps[i]
        if i < len(replacements):
            yield replacements[i]


def _stratified(total, count):
    return [i*(total-1)//(count-1) for i in range(count)] if count>1 else [0]


def _adaptive_indices(total, count, scores, neighbors, *, seed_indices=()):
    # Fixed prefix independent of budget; a larger bounded budget replays
    # all earlier paths. Full exact mode uses canonical index order instead.
    seeds = dict.fromkeys((*seed_indices, 0, total-1, (total-1)//2))
    seen = set()
    frontiers = {}
    for i in range(count):
        candidate = next((x for x in seeds if x not in seen), None)
        if candidate is None:
            for parent in sorted(sorted(scores), key=scores.get, reverse=True):
                if parent not in frontiers:
                    frontiers[parent] = iter(neighbors(parent))
                candidate = next((x for x in frontiers[parent] if x not in seen), None)
                if candidate is not None:
                    break
        if candidate is None:
            # All scored neighborhoods exhausted or no legal seed; scan
            # unseen indexes, bounded by the number already evaluated.
            candidate = next(x for x in range(total) if x not in seen)
        seen.add(candidate)
        yield candidate


def _cycle_at(groups, index, turns):
    base = factorial(len(groups))*prod(map(len,groups))
    path = []
    for turn in range(1, turns+1):
        digit, index = divmod(index, base**(turns-turn))
        path.extend(dict(a, turn=turn) for a in _path_at(groups,digit))
    return path


def _cycle_neighbors(groups, index, turns, preferred_turn=None):
    base = factorial(len(groups))*prod(map(len,groups))
    order = list(range(turns))
    if preferred_turn is not None:
        order.remove(preferred_turn)
        order.insert(0, preferred_turn)
    for turn in order:
        place = base**(turns-1-turn)
        digit = index//place % base
        for neighbor in _neighbors(groups,digit):
            yield index+(neighbor-digit)*place



def _guided_seeds(groups, scenario, turns):
    """Bounded deterministic seeds from explicit support opportunities.

    Initial cooldown only orders seed candidates, never excludes one. Each
    seed is replayed by the normal validator; no extra actions or score
    adjustments are inferred. Rotate support skills across turns to avoid
    choosing only a single repeated skill/ordering pattern.
    """
    members = {m['unit_id']: m for m in scenario['members']}
    starts = {(e['unit_id'], e['event']): e for e in scenario['events'] if 'unit_id' in e}
    base = factorial(len(groups))*prod(map(len,groups))
    providers = []
    for group in groups:
        u = group[0]['unit_id']
        m = members[u]
        support = []
        for a in group:
            sid = a.get('candidate', {}).get('skill_id')
            if (any(e['event']=='tololo_water_stack' or
                    (e['event']=='observe_active' and e['recipient_id']!=u)
                    for e in a.get('events', ())) or
                (m['doll_id']==1047 and (
                    ((u,sf.START) in starts and sid==sf.info_skill(m['rank'])) or
                    ((u,sf.TALIS_START) in starts and sid==sf.talis_skill(m['rank'])) or
                    ((u,sf.OVERFLOW_START) in starts and sid==sf.overflow_skill(m['rank']))))):
                support.append(a)
        if support:
            initial = starts.get((u,'team_resource_start'), {})
            cd = {c['skill_id']:c['remaining'] for c in initial.get('initial_cooldowns', ())}
            support.sort(key=lambda a: cd.get(a.get('candidate',{}).get('skill_id'),0))
            providers.append((u,support))

    def encode(chosen):
        index = 0
        for actions in chosen:
            path = [dict(unit_id=a['unit_id'], action_id=a['id']) for a in actions]
            index = index*base + _path_index(groups,path)
        return index

    if providers:
        # Each of up to four providers gets a chance before a second
        # variant. The caller caps the number of retained seeds.
        for variant in range(2):
            for u, options in providers[:4]:
                chosen = []
                for t in range(turns):
                    first = options[(variant+t)%len(options)]
                    chosen.append([first]+[g[0] for g in groups if g[0]['unit_id']!=u])
                yield encode(chosen)
    if turns>1 and len(groups)>1:
        # Independently vary turn order, rather than selecting every k-th
        # flat index (which can alias the least-significant permutation).
        defaults = [g[0] for g in groups]
        for offset in (0,1):
            yield encode([defaults if (t+offset)%2==0 else list(reversed(defaults)) for t in range(turns)])


def _guided_neighbors(groups, index, turns, preferred_turn=None):
    """Round-robin local changes across turns; repair blocked turn first."""
    base = factorial(len(groups))*prod(map(len,groups))
    order = list(range(turns))
    if preferred_turn is not None:
        order.remove(preferred_turn)
        order.insert(0,preferred_turn)
    streams = []
    for turn in order:
        place = base**(turns-1-turn)
        digit = index//place % base
        streams.append((place,digit,iter(_neighbors(groups,digit))))
    while streams:
        remaining = []
        for place,digit,stream in streams:
            neighbor = next(stream,None)
            if neighbor is not None:
                yield index+(neighbor-digit)*place
                remaining.append((place,digit,stream))
        streams = remaining

def _best_turns(result):
    if not result['best_orders']:
        return []
    path = result['best_orders'][0]
    rows = {len(b['path']):b for b in result['branches'] if b['status']=='replayed'
            and b['path']==path[:len(b['path'])]}
    report = []
    previous = Decimal(0)
    for i,a in enumerate(path,1):
        if i<len(path) and path[i]['turn']==a['turn']:
            continue
        row = rows[i]
        total = row['modeled_delta']['after']
        with localcontext() as ctx:
            ctx.prec = 256
            damage = total-previous
        report.append(dict(turn=a['turn'], event_count=row['snapshot']['event_count'], expected_damage=damage, cumulative_damage=total,
            resources=deepcopy(row['snapshot']['resources']), mechty_sleepwalking=deepcopy(row['snapshot']['mechty_sleepwalking']), mechty_dream=deepcopy(row['snapshot'].get('mechty_dream',{})), qiongjiu=deepcopy(row['snapshot']['qiongjiu']), peritya=deepcopy(row['snapshot']['peritya']), klukai_counter=deepcopy(row['snapshot']['klukai_counter']),
            klukai_acid=deepcopy(row['snapshot']['klukai_acid']), klukai_acid_events=deepcopy(row['snapshot']['klukai_acid_events']),
            nominal_mechty_grenade_damage=sum(e['assumed_damage'] for e in row['snapshot']['mechty_grenades'] if e['turn']==a['turn']),
            mechty_grenades=[deepcopy(e) for e in row['snapshot']['mechty_grenades'] if e['turn']==a['turn']],
            nominal_acid_tick_damage=sum(e['assumed_damage'] for e in row['snapshot']['klukai_acid_ticks'] if e['before_turn']==a['turn']),
            klukai_acid_ticks=[deepcopy(e) for e in row['snapshot']['klukai_acid_ticks'] if e['before_turn']==a['turn']],
            klukai_toxic_events=[deepcopy(e) for e in row['snapshot']['klukai_toxic_events'] if e['turn']==a['turn']],
            klukai_toxic_bursts=[deepcopy(e) for e in row['snapshot']['klukai_toxic_bursts'] if e['turn']==a['turn']],
            nominal_toxic_burst_damage=sum(e['assumed_damage'] for e in row['snapshot']['klukai_toxic_bursts'] if e['turn']==a['turn']),
            klukai_counter_events=[deepcopy(e) for e in row['snapshot']['klukai_counter_events'] if e['turn']==a['turn']], actions=[x for x in path if x['turn']==a['turn']],
            mechty_action_receipts=[dict(action_id=path[j-1]['action_id'], **deepcopy(rows[j]['mechty_dream_receipt'])) for j in range(1,i+1) if path[j-1]['turn']==a['turn'] and 'mechty_dream_receipt' in rows[j]]))
        cycle_rows = [dict(action_id=path[j-1]['action_id'], **deepcopy(rows[j]['springfield_cycle_receipt'])) for j in range(1,i+1) if path[j-1]['turn']==a['turn'] and 'springfield_cycle_receipt' in rows[j]]
        if cycle_rows:
            report[-1]['springfield_action_receipts']=cycle_rows
        if row['snapshot'].get('daiyan'):
            report[-1]['daiyan']=deepcopy(row['snapshot']['daiyan'])
        if row['snapshot']['tololo']:
            report[-1]['tololo']=deepcopy(row['snapshot']['tololo'])
        previous = total
    return report


class _PathRefinementMemo:
    """Search-local, per-team screening receipts with bounded retention."""
    def __init__(self, max_bytes=2*1024*1024):
        self.max_bytes = max_bytes
        self.retained_bytes = 0
        self.scenarios = {}

    def scenario(self, scenario, *, store):
        try:
            key = _freeze(scenario)
            if key in self.scenarios:
                return self.scenarios[key]
            if store:
                size = _snapshot_bytes(key)
                if self.retained_bytes + size <= self.max_bytes:
                    rows = self.scenarios[key] = {}
                    self.retained_bytes += size
                    return rows
        except (TypeError, RecursionError):
            pass
        return None

    def remember(self, rows, index, result):
        if rows is None or index in rows:
            return
        try:
            size = _snapshot_bytes(index, result)
            if self.retained_bytes + size <= self.max_bytes:
                rows[index] = deepcopy(result)
                self.retained_bytes += size
        except (TypeError, RecursionError):
            pass


def _path_receipt(result):
    # Only clean paths are retained. Keep the first blocked action for
    # deterministic adaptive guidance, plus the exact winning receipts.
    receipt = {k: result[k] for k in ('replay_calls','status_counts','max_replay_events',
        'boundary_failure_count','ranked_orders','best_orders','best_replay_events',
        'best_unit_damage_delta')}
    blocked = next((b for b in result['branches'] if b['status']=='blocked'),None)
    receipt['branches'] = [dict(status='blocked',path=blocked['path'])] if blocked is not None else []
    receipt['best_turns'] = _best_turns(result) if result['best_orders'] else []
    return receipt


def _evaluate_paths(scenario, budget, strategy='stratified', *, _reuse_replays=True, _reuse_branches=False,
                    _refinement_memo=None, _store_screening=False):
    if budget is None:
        result = search_team_rounds(**scenario)
        return dict(result, evaluated_orders=result['declared_orders'], path_coverage_complete=True,
                    path_search_mode='exhaustive_declared', best_turns=_best_turns(result))
    groups = []
    actions = scenario['rounds'][0]['actions']
    for member in scenario['members']:
        groups.append([a for a in actions if a['unit_id']==member['unit_id']])
    turns = len(scenario['rounds'])
    total = (factorial(len(groups))*prod(map(len,groups)))**turns
    count = min(budget,total)
    # All modes replay actual paths; no partial mode supplies an upper bound.
    scores = {}
    blocked_turns = {}
    indexes = []
    if strategy=='guided' and count<total:
        # Cap fixed seeds independent of the requested budget so refinement
        # reuses the same evaluated prefix. Preserve room for feedback.
        seeds = list(islice(dict.fromkeys(_guided_seeds(groups,scenario,turns)),4))
        # Keep the three legacy anchors near the front; support seeds alone
        # can starve ordinary legal paths under a tiny budget.
        candidates = _adaptive_indices(total,count,scores,
            lambda i: _guided_neighbors(groups,i,turns,blocked_turns.get(i)), seed_indices=(*seeds[:1],0,total-1,(total-1)//2,*seeds[1:]))
    elif strategy=='adaptive' and count<total:
        candidates = _adaptive_indices(total,count,scores,lambda i: _cycle_neighbors(groups,i,turns,blocked_turns.get(i)))
    else:
        candidates = _stratified(total,count)
    best_score, best_orders, best_events, best_damage, best_turns = None, [], None, None, []
    statuses, diagnostics = Counter(), []
    ranked, boundaries, max_replay_events = 0, 0, 0
    memo = TeamReplayMemo(max_branches=4 if _reuse_branches else 0, branch_stride=12) if _reuse_replays else None
    logical_replays = 0
    price = buff_damage._hit_memo() if _reuse_replays else None
    selection_memo = _SelectionMemo() if _reuse_replays else None
    reused_paths = saved_replay_requests = 0
    receipts = (_refinement_memo.scenario(scenario, store=_store_screening)
                if _refinement_memo is not None else None)
    for i in candidates:
        indexes.append(i)
        path = _cycle_at(groups,i,turns)
        if receipts is not None and i in receipts:
            result = deepcopy(receipts[i])
            reused_paths += 1
            saved_replay_requests += result['replay_calls']
        else:
            with buff_damage._use_search_price(price), _use_search_selection(selection_memo):
                result = search_team_rounds(**scenario, selected_path=path, selected_path_only=True, _replay_memo=memo)
            logical_replays += result['replay_calls']
            if _store_screening and receipts is not None:
                if set(result['status_counts']) <= {'replayed','blocked'} and not result['boundary_failure_count']:
                    _refinement_memo.remember(receipts, i, _path_receipt(result))
        statuses.update(result['status_counts'])
        max_replay_events = max(max_replay_events, result['max_replay_events'])
        boundaries += result['boundary_failure_count']
        diagnostics.extend(b for b in result['branches'] if b['status'] not in ('replayed','blocked') or 'boundary_error' in b)
        ranked += result['ranked_orders']
        if not result['best_orders']:
            # A blocked multi-turn path is not a ranked result. Its longest
            # legal prefix can nevertheless guide the next candidate towards
            # a feasible skill choice at the first blocked action.
            if turns>1 and strategy in ('adaptive','guided') and set(result['status_counts']) <= {'replayed','blocked'} and not result['boundary_failure_count']:
                blocked = next((b for b in result['branches'] if b['status']=='blocked'),None)
                if blocked is not None:
                    length = len(blocked['path'])-1
                    blocked_turns[i] = blocked['path'][-1]['turn']-1
                    scores[i] = (0,length,Decimal(0))
            continue
        with localcontext() as ctx:
            ctx.prec = 256
            score = sum((v['after'] for v in result['best_unit_damage_delta'].values()), Decimal(0))
        scores[i] = (1,len(path),score) if turns>1 else score
        if best_score is None or score>best_score:
            best_score, best_orders = score, list(result['best_orders'])
            best_events, best_damage = result['best_replay_events'], result['best_unit_damage_delta']
            best_turns = result['best_turns'] if 'best_turns' in result else _best_turns(result)
        elif score==best_score:
            best_orders.extend(result['best_orders'])
    return dict(declared_orders=total, evaluated_orders=count, path_coverage_complete=count==total,
                **(dict(refinement_path_reuse=dict(reused_paths=reused_paths, newly_evaluated_paths=count-reused_paths,
                    avoided_logical_replay_requests=saved_replay_requests)) if _refinement_memo is not None else {}),
                max_replay_events=max_replay_events,
                replay_cache=memo.stats() if memo is not None else dict(requests=logical_replays, actual_replays=logical_replays, cache_hits=0, avoided_event_replays=0, evictions=0, peak_entries=0, peak_retained_events=0, peak_estimated_bytes=0, plan_cache_hits=0, branch_hits=0, branch_avoided_events=0, branch_stores=0, peak_branch_estimated_bytes=0),
                path_search_mode=('exhaustive_selected_paths' if count==total else
                                  'guided_selected_paths' if strategy=='guided' else 'adaptive_selected_paths' if strategy=='adaptive' else 'bounded_selected_paths'),
                sampled_path_indices=indexes, ranked_orders=ranked, status_counts=dict(statuses),
                boundary_failure_count=boundaries, branches=diagnostics, best_orders=best_orders,
                best_replay_events=best_events,best_unit_damage_delta=best_damage,best_turns=best_turns)


def _support_opportunities(team, bank):
    """Declared cross-doll opportunities, not proof of activation or damage."""
    edges = set()
    for did in team:
        for action in bank[did]['actions']:
            for event in action['events']:
                recipient = event.get('recipient_doll_id')
                if event['event'] == 'observe_active' and recipient in team and recipient != did:
                    edges.add((did, recipient, 'explicit_buff'))
        if did==1047 and sf.TALIS_FIELD in bank[did] and bank[did]['rank']>=3 and 1025 in team:
            eligible=set(bank[did][sf.TALIS_FIELD]['eligible_tololo_skill_ids'])
            if any(e['event']=='confirmed_hit' and e['hit']['element']=='water' and e['hit']['selection']['skill_id'] in eligible for a in bank[1025]['actions'] for e in a['events']):
                edges.add((did,1025,sf.TALIS_FIELD))
        if did==1047 and sf.TALIS_FIELD in bank[did] and bank[did]['rank']>=3:
            cfg=bank[did][sf.TALIS_FIELD]
            for ally in team:
                if any(sf.ally_water_eligible(cfg,ally,bank[ally]['rank'],e) for a in bank[ally]['actions'] for e in a['events']):
                    edges.add((did,ally,sf.TALIS_FIELD))
        if did==1047 and sf.OVERFLOW_FIELD in bank[did] and 1025 in team and any(e['event']=='confirmed_hit' and e['hit']['element']=='water' for a in bank[1025]['actions'] for e in a['events']):
            edges.add((did,1025,sf.OVERFLOW_FIELD))
        if did==1047 and sf.MULTI_HEALTH_FIELD in bank[did].get(sf.OVERFLOW_FIELD,{}):
            cfg=bank[did].get(sf.TALIS_FIELD,{})
            panels={p['doll_id'] for p in bank[did][sf.OVERFLOW_FIELD][sf.MULTI_HEALTH_FIELD]['recipient_panels']}
            for ally in team:
                if ally in panels and any(sf.ally_water_eligible(cfg,ally,bank[ally]['rank'],e) for a in bank[ally]['actions'] for e in a['events']):
                    edges.add((did,ally,sf.OVERFLOW_FIELD))
        if sf.FIELD in bank[did]:
            for ally in team:
                if ally != did and any(e['event'] in _DIRECT_EVENTS and e['hit']['element']=='water' for a in bank[ally]['actions'] for e in a['events']):
                    edges.add((did, ally, sf.FIELD))
        if did==1025:
            eligible_water=set(bank[did]['tololo']['reviewed_ally_water_skill_ids'])
            for ally in team:
                if ally not in (1025,1027) and any(e['event'] in _DIRECT_EVENTS and e['hit']['element']=='water' and e['hit']['selection']['skill_id'] in eligible_water for a in bank[ally]['actions'] for e in a['events']):
                    edges.add((did, ally, 'tololo_water_stack'))
        for field, attack_type in (('qiongjiu_support', 'single'), ('peritya_support', 'area')):
            support = bank[did].get(field)
            if not support:
                continue
            eligible = set(support['eligible_source_skill_ids'])
            for ally in team:
                if ally == did:
                    continue
                if any((e['event'] in _DIRECT_EVENTS or e['event']=='daiyan_attack') and e['hit']['attack_type'] == attack_type
                       and (e['hit']['selection'].get('mechty_dream_variant_id', a['candidate']['skill_id'])
                            if field == 'qiongjiu_support' else a['candidate']['skill_id']) in eligible
                       for a in bank[ally]['actions'] for e in a['events']):
                    edges.add((did, ally, field))
    return sorted(edges)


def _dynamic_refinement(shortlist, evaluate, initial, ceiling, total_budget, policy='score'):
    """Progressively deepen a bounded shortlist, charging full requested stage slots.

    This is a heuristic, not an upper-bound search. Charging even cached slots
    ensures that actual path evaluations cannot exceed the requested total.
    """
    latest = [row for row, _ in shortlist]
    budgets = [initial] * len(shortlist)
    stages = []
    growth = [Decimal(0)] * len(shortlist)
    remaining = total_budget
    step = min(4, max(1, (ceiling - initial + 1) // 2))

    def eligible(i):
        return (latest[i]['status'] in ('ranked', 'no_complete_path')
                and not latest[i]['path_coverage_complete']
                and budgets[i] < ceiling and remaining > budgets[i]
                and (latest[i].get('auto_mechty_awaken') or latest[i]['declared_orders'] > budgets[i]))

    def deepen(i, allowance=None, reason="initial_opportunity"):
        nonlocal remaining
        requested = min(ceiling, budgets[i] + step, remaining,
                        (ceiling if latest[i].get('auto_mechty_awaken') else latest[i]['declared_orders']), allowance if allowance is not None else remaining)
        previous, memo = shortlist[i]
        prior = latest[i]
        prior_budget = budgets[i]
        row = evaluate(previous['doll_ids'], requested, memo, True)
        if 'expected_damage' in previous:
            row['screening_expected_damage'] = previous['expected_damage']
        row['screening_status'] = previous['status']
        row['refinement_requested_path_budget'] = requested
        if policy == 'growth_diversity':
            growth[i] = Decimal(0)
            if prior['status'] == row['status'] == 'ranked':
                with localcontext() as ctx:
                    ctx.prec = 256
                    growth[i] = max(Decimal(0), row['expected_damage'] - prior['expected_damage']) / (requested-prior_budget)
        latest[i] = row
        budgets[i] = requested
        remaining -= requested
        reuse = row.get('refinement_path_reuse', {})
        stages.append(dict(doll_ids=list(row['doll_ids']), requested_path_budget=requested,
            evaluated_orders=row.get('evaluated_orders', 0),
            reused_prior_orders=reuse.get('reused_paths', 0),
            newly_evaluated_orders=row.get('evaluated_orders', 0)-reuse.get('reused_paths', 0),
            avoided_logical_replay_requests=reuse.get('avoided_logical_replay_requests', 0),
            status=row['status'], **({'expected_damage': row['expected_damage']} if row['status']=='ranked' else {}),
            **(dict(selection_reason=reason, observed_gain_per_added_slot=growth[i]) if policy=='growth_diversity' else {})))

    # Give every retained candidate one opportunity before score-based allocation.
    for i in range(len(shortlist)):
        if eligible(i):
            reserve = sum(eligible(j) for j in range(i+1, len(shortlist))) * (initial+1)
            deepen(i, max(initial+1, remaining-reserve))
    growth_turn = True
    while True:
        options = [i for i in range(len(shortlist)) if eligible(i)]
        if not options:
            break
        # Ranked candidates first, then unresolved feasibility (not errors).
        # Stable shortlist order breaks exact ties, with no fabricated damage.
        improving = [j for j in options if latest[j]['status']=='ranked' and growth[j]>0]
        if policy=='growth_diversity' and growth_turn and improving:
            i = max(improving, key=lambda j: (growth[j], latest[j]['expected_damage'], -j))
            reason = 'observed_growth'
        else:
            i = max(options, key=lambda j: (latest[j]['status']=='ranked',
                latest[j].get('expected_damage', Decimal(0)), -j))
            reason = 'current_score'
        deepen(i, reason=reason)
        growth_turn = not growth_turn
    return [row for row, budget in zip(latest, budgets) if budget>initial], dict(
        mode='dynamic', requested_total_path_budget=total_budget,
        charged_path_slots=total_budget-remaining, unused_path_slots=remaining,
        stage_count=len(stages), stages=stages,
        stage_evaluated_orders=sum(s['evaluated_orders'] for s in stages),
        stage_newly_evaluated_orders=sum(s['newly_evaluated_orders'] for s in stages),
        stage_reused_prior_orders=sum(s['reused_prior_orders'] for s in stages),
        stage_avoided_logical_replay_requests=sum(s['avoided_logical_replay_requests'] for s in stages),
        shortlisted_teams=[r['doll_ids'] for r,_ in shortlist])


def search_roster(*, revision, team_size, required, excluded, templates, target, pool=None,
                  offset=0, max_teams=16, bundle=None, panel_session=None,
                  confirmed_account_panel_no_overlap=False, path_budget=None,
                  path_strategy='stratified', team_budget=None, team_strategy='stratified',
                  refine_top=None, refine_path_budget=None, turns=1, turn_boundary=None,
                  auto_mechty_awaken=False, refine_total_budget=None, refine_policy="score"):
    """Enumerate team combinations, then search the actual engine per team.

    Pages are over template-ready teams, never a global optimum assertion.
    The account path binds only verified exact account panels; it has no
    synthetic fallback. Conditional buff rows refer to persistent doll IDs.
    """
    if revision != REVISION:
        raise ValueError('지원 전투 참조 리비전 필요')
    size = _int(team_size, 1, 6, '제대 인원')
    turns = _int(turns, 1, 4, '전투 턴 수')
    if turns == 1:
        if turn_boundary is not None:
            raise ValueError('1턴 탐색에는 턴 경계 설정 불필요')
    else:
        _shape(turn_boundary, ('cooldowns_tick','buffs_tick','external_gains'))
        if any(type(turn_boundary[k]) is not bool for k in ('cooldowns_tick','buffs_tick')):
            raise ValueError('쿨타임/버프 턴 경과 여부 명시 필요')
        gains = turn_boundary['external_gains']
        if not isinstance(gains,list) or len(gains)>128:
            raise ValueError('별도 지수 획득 목록 필요')
        for g in gains:
            _shape(g, ('doll_id','points'))
            _int(g['points'],1,64,'턴 경계 지수 획득')
        _ids([g['doll_id'] for g in gains],'턴 경계 지수 획득 인형')
    limit = _int(max_teams, 1, _MAX_TEAMS, '페이지 제대 수')
    offset = _int(offset, 0, 1000000000, '페이지 시작')
    if path_budget is not None:
        _int(path_budget, 1, 32, '제대별 명시 경로 탐색 예산')
    if path_strategy not in ('stratified', 'adaptive', 'guided') or (path_strategy in ('adaptive','guided') and path_budget is None):
        raise ValueError('적응 경로 탐색은 명시 경로 예산 필요')
    if team_strategy not in ('stratified', 'adaptive') or (team_strategy=='adaptive' and team_budget is None):
        raise ValueError('적응 제대 탐색은 전체 범위 제대 예산 필요')
    if team_budget is not None:
        _int(team_budget, 1, 128, '전체 범위 제대 예산')
        if offset:
            raise ValueError('전체 범위 탐색과 페이지 시작 혼용 금지')
    if refine_top is not None:
        _int(refine_top, 1, 16, '정밀 재탐색 제대 수')
        _int(refine_path_budget, 1, 32, '정밀 경로 예산')
        if path_strategy not in ('adaptive','guided') or path_budget is None or refine_path_budget<=path_budget:
            raise ValueError('정밀 재탐색은 더 큰 적응 경로 예산 필요')
    elif refine_path_budget is not None:
        raise ValueError('정밀 재탐색 제대 수 필요')
    if refine_total_budget is not None:
        if refine_top is None:
            raise ValueError('동적 정밀 탐색에는 정밀 제대 수와 경로 상한 필요')
        _int(refine_total_budget, path_budget+1, 512, '동적 정밀 탐색 전체 단계 경로 예산')
    if refine_policy not in ('score', 'growth_diversity') or (refine_policy != 'score' and refine_total_budget is None):
        raise ValueError('동적 정밀 탐색 정책 오류')
    if type(auto_mechty_awaken) is not bool:
        raise ValueError('자동 각성 여부는 불리언 필요')
    if auto_mechty_awaken and (path_budget is None or path_budget < turns+1):
        raise ValueError('자동 각성은 유지 및 각 턴 비교를 위한 경로 예산 필요')
    account = bundle is not None
    if account:
        if (not bundle.complete_capture or bundle.manifest.get('reference_data', {}).get('sha256') != VALIDATED_PANEL_REFERENCE
                or panel_session is None or confirmed_account_panel_no_overlap is not True):
            raise ValueError('검증된 전체 계정 CSV 및 중복 없는 계정 계산 패널 확인 필요')
        rows = bundle.rows['dolls.csv']
        owned = {int(r['doll_id']): r for r in rows}
        if len(owned) != len(rows):
            raise ValueError('계정 인형 중복')
        chosen = set(owned) if pool is None else _ids(pool, '후보 풀')
        if not chosen <= owned.keys():
            raise ValueError('보유 인형만 후보 지정 가능')
    else:
        if panel_session is not None or confirmed_account_panel_no_overlap is not False:
            raise ValueError('합성 연구에 계정 패널 설정 금지')
        chosen = _ids(pool, '합성 후보 풀')
        owned = {}
    locked = _ids(required, '필수 인형')
    banned = _ids(excluded, '제외 인형')
    if not (locked | banned) <= chosen or locked & banned:
        raise ValueError('필수/제외 인형은 후보 풀 내에서 서로 달라야 함')
    if turns > 1 and not {g['doll_id'] for g in turn_boundary['external_gains']} <= chosen:
        raise ValueError('턴 경계 지수 획득은 후보 풀 인형만 지정 가능')
    chosen -= banned
    if not len(locked) <= size <= len(chosen):
        raise ValueError('필수 인형과 제대 인원/후보 수 불일치')
    _shape(target, ('target_id', 'target_base_defense', 'cover_multiplier'))
    _int(target['target_id'], 7, 1000000, '공통 적 ID')
    if not isinstance(templates, list) or len(templates) > 128:
        raise ValueError('인형별 템플릿 목록 최대 128개')
    bank = {}
    for row in templates:
        did = _template(row, account)
        if row.get('mechty_sleepwalking',{}).get('awaken_turn',1)>turns:
            raise ValueError('각성 턴은 전투 범위 내에 있어야 함')
        if turns!=1 and 'strong_acid' in row.get('klukai_counter',{}) and 'lifecycle' not in row['klukai_counter']['strong_acid']:
            raise ValueError('다중 턴 강산 연구는 명시 수명 가설 필요')
        if did in bank:
            raise ValueError('중복 인형 템플릿')
        bank[did] = row
    if auto_mechty_awaken:
        cfg = bank.get(1051, {}).get('mechty_sleepwalking', {})
        if 1051 not in chosen or cfg.get('assume_active_through_horizon') is not True or 'mechty_dream' in bank.get(1051, {}):
            raise ValueError('자동 각성은 후보 풀의 독립 몽유 유지 템플릿 필요')
    ready = set()
    missing = []
    for did in sorted(chosen):
        row = bank.get(did)
        if row is None:
            reason = 'missing_template'
        elif account and (owned[did].get('rank_reference_status') != 'catalog_consistent'
                          or str(owned[did].get('rank')) != str(row['rank'])):
            reason = 'account_rank_mismatch'
        else:
            ready.add(did)
            continue
        missing.append(dict(doll_id=did, reason=reason))
    count = _count(len(chosen-locked), size-len(locked))
    ready_count = _count(len(ready-locked), size-len(locked)) if locked <= ready else 0
    if offset > ready_count:
        raise ValueError('탐색 페이지 범위 초과')
    values = sorted(ready-locked)
    team_scores, indices = {}, []
    if team_budget is not None and ready_count:
        sample_count = min(ready_count,team_budget)
        candidates = (_adaptive_indices(ready_count,sample_count,team_scores,
                        lambda i: _team_neighbors(values,size-len(locked),i))
                      if team_strategy=='adaptive' and sample_count<ready_count
                      else _stratified(ready_count,sample_count))
    else:
        candidates = range(offset,min(ready_count,offset+limit))
    def evaluate_one(team, budget, bank, memo=None, store=False):
        row = dict(doll_ids=team, mechanic_coverage=dict(
            makiatto_critical_chain=1034 in team and any(
                a['candidate']['skill_id'] in SKILL_CRITICAL_CHAINS for a in bank[1034]['actions']),
            tololo_base_passive=1025 in team,
            **({sf.TALIS_FIELD:True} if 1047 in team and sf.TALIS_FIELD in bank[1047] else {}),
            **({'springfield_multi_talis_hypothesis':True} if 1047 in team and sf.MULTI_FIELD in bank[1047].get(sf.TALIS_FIELD,{}) else {}),
            **({'springfield_talis_water_hypothesis':True} if 1047 in team and sf.WATER_FIELD in bank[1047].get(sf.TALIS_FIELD,{}) else {}),
            **({sf.OVERFLOW_FIELD:True} if 1047 in team and sf.OVERFLOW_FIELD in bank[1047] else {}),
            **({'springfield_multi_health_hypothesis':True} if 1047 in team and sf.MULTI_HEALTH_FIELD in bank[1047].get(sf.OVERFLOW_FIELD,{}) else {}),
            **({'springfield_friendship_hypothesis':True} if 1047 in team and sf.FRIENDSHIP_FIELD in bank[1047].get(sf.OVERFLOW_FIELD,{}) else {}),
            **({sf.CYCLE_FIELD:True} if 1047 in team and sf.CYCLE_FIELD in bank[1047] else {}),
            **({sf.FIELD:True} if 1047 in team and sf.FIELD in bank[1047] else {}),
            **({'daiyan_partial_stack':True} if 1032 in team and 'daiyan' in bank[1032] else {}),
            **({nk.FIELD:True} if 1055 in team and nk.FIELD in bank[1055] else {}),
            qiongjiu_basic=1027 in team,
            qiongjiu_support_source_skills=deepcopy(bank[1027].get('qiongjiu_support', {}).get('eligible_source_skill_ids', [])) if 1027 in team else [],
            peritya_support_source_skills=deepcopy(bank[1021].get('peritya_support',{}).get('eligible_source_skill_ids',[])) if 1021 in team else [],
            peritya_leap_support=1021 in team and 'leap_hit' in bank[1021].get('peritya_support',{}),
            peritya_recast_support=1021 in team and 1052 in team and bank[1021].get('peritya_support',{}).get('assume_recast_triggers_support') is True and any('klukai_drift' in a and a['candidate']['skill_id'] in bank[1021]['peritya_support']['eligible_source_skill_ids'] for a in bank[1052]['actions']),
            klukai_nominal_acid=1052 in team and 'strong_acid' in bank[1052].get('klukai_counter',{}),
            klukai_nominal_acid_lifecycle=1052 in team and 'lifecycle' in bank[1052].get('klukai_counter',{}).get('strong_acid',{}),
            klukai_nominal_toxic_cast=1052 in team and 'cast_research' in bank[1052].get('klukai_counter',{}).get('strong_acid',{}).get('toxic_lifecycle',{}),
            klukai_nominal_toxic_formula=1052 in team and 'panel_formula' in bank[1052].get('klukai_counter',{}).get('strong_acid',{}).get('toxic_lifecycle',{}).get('cast_research',{}),
            klukai_nominal_rank6_global=1052 in team and 'global_research' in bank[1052].get('klukai_counter',{}).get('strong_acid',{}).get('toxic_lifecycle',{}),
            klukai_nominal_toxic_lifecycle=1052 in team and 'toxic_lifecycle' in bank[1052].get('klukai_counter',{}).get('strong_acid',{}),
            klukai_nominal_counter=1052 in team and 'klukai_counter' in bank[1052],
            mechty_rank6_passive=1051 in team and 'mechty_rank6_passive' in bank[1051],
            mechty_sleepwalking=1051 in team and 'mechty_sleepwalking' in bank[1051],
            mechty_scheduled_awaken=1051 in team and 'awaken_turn' in bank[1051].get('mechty_sleepwalking',{}),
            mechty_grenades=1051 in team and 'grenades' in bank[1051].get('mechty_sleepwalking',{}),
            mechty_grenade_support=1051 in team and 1021 in team and 'peritya_support' in bank[1021] and bank[1051].get('mechty_sleepwalking',{}).get('grenades',{}).get('assume_area_grenade_triggers_support') is True,
            mechty_grenade_counter=1051 in team and 1052 in team and 'klukai_counter' in bank[1052] and bank[1051].get('mechty_sleepwalking',{}).get('grenades',{}).get('assume_positive_grenades_count_for_klukai') is True,
            mechty_grenade_panel_formula=1051 in team and 'panel_formula' in bank[1051].get('mechty_sleepwalking',{}).get('grenades',{}),
            mechty_sleepwalking_night=1051 in team and bank[1051].get('mechty_sleepwalking',{}).get('assume_sleepwalking_night_followup') is True,
            mechty_dream_followup=1051 in team and 'mechty_dream' in bank[1051],
            mechty_guardian_support=1051 in team and 1021 in team and 'peritya_support' in bank[1021] and bank[1051].get('mechty_dream',{}).get('assume_guardian_peritya_in_range_and_additive_excluded') is True,
            klukai_drift_base_recast=1052 in team and any('klukai_drift' in a for a in bank[1052]['actions'])))
        try:
            scenario, members = _compile(team, bank, target, turns, turn_boundary)
            if account:
                evaluated = prepare_account_round_input(bundle, revision=revision, doll_ids=team, **scenario,
                    confirm_equipment=[], confirm_phenomena=[], account_panel_doll_ids=team,
                    confirmed_account_panel_no_overlap=True, panel_session=panel_session)
                if 1047 in team and sf.FIELD in bank[1047] and next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1047):
                    raise ValueError('스프링필드 거짓 정보 연구는 장착 키 없는 계정만 지원')
                if 1032 in team and 'daiyan' in bank[1032] and next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1032):
                    raise ValueError('대연 기본 부분 모델은 장착 키 없는 계정만 지원')
                if 1025 in team and next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1025):
                    raise ValueError('토로로 기본 패시브 연구는 장착 키 없는 계정만 지원')
                if 1021 in team and 'peritya_support' in bank[1021]:
                    keys = next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1021)
                    if (921021 in keys) != ('leap_hit' in bank[1021]['peritya_support']):
                        raise ValueError('계정 관측 도약키와 지원 템플릿 불일치')
                if row['mechanic_coverage']['klukai_drift_base_recast']:
                    keys = next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1052)
                    if 205205 in keys:
                        raise ValueError('좁은 결전기 계정 키 변형 미지원')
                if row['mechanic_coverage']['mechty_dream_followup'] and set(next(c['key_ids'] for c in evaluated['loadout_coverage'] if c['doll_id']==1051)) & ({205103,205104,901051} if bank[1051]['mechty_dream'].get('assume_sleepwalking_night_followup') is True else {205103,205104,901051,921051}):
                    raise ValueError('미슈티 계정 키 변형 연구 미지원')
                result = _evaluate_paths(evaluated['scenario'],budget,path_strategy, _refinement_memo=memo, _store_screening=store)
                row.update(panel_coverage=evaluated['panel_coverage'], loadout_coverage=evaluated['loadout_coverage'])
            else:
                result = _evaluate_paths(dict(revision=revision, members=members, **scenario),budget,path_strategy, _refinement_memo=memo, _store_screening=store)
            row.update(declared_orders=result['declared_orders'], ranked_orders=result['ranked_orders'],
                       max_replay_events=result['max_replay_events'],
                       status_counts=result['status_counts'], evaluated_orders=result['evaluated_orders'],
                       path_coverage_complete=result['path_coverage_complete'], path_search_mode=result['path_search_mode'])
            if 'replay_cache' in result:
                row['replay_cache'] = result['replay_cache']
            if 'refinement_path_reuse' in result:
                row['refinement_path_reuse'] = result['refinement_path_reuse']
            if 'sampled_path_indices' in result:
                row['sampled_path_indices']=result['sampled_path_indices']
            if set(result['status_counts']) - {'replayed', 'blocked'} or result['boundary_failure_count']:
                row.update(status='unresolved_paths', diagnostics=[dict(path=b['path'], status=b['status'],
                    reason=b.get('error', b.get('readiness', b.get('boundary_error'))))
                    for b in result['branches'] if b['status'] not in ('replayed', 'blocked') or 'boundary_error' in b])
            elif not result['best_orders']:
                row.update(status='no_complete_path')
            else:
                with localcontext() as ctx:
                    ctx.prec = 256
                    score = sum((v['after'] for v in result['best_unit_damage_delta'].values()), Decimal(0))
                row.update(status='ranked', expected_damage=score, best_orders=result['best_orders'], members=members,
                           best_replay_events=result['best_replay_events'], best_event_count=len(result['best_replay_events']), unit_damage=result['best_unit_damage_delta'],
                           best_turns=result['best_turns'],
                           action_catalog=[dict(action_id=a['id'], doll_id=team[a['unit_id']-1],
                               skill_id=(a['tololo_attacks'][0]['hit']['selection']['skill_id'] if 'tololo_attacks' in a else a.get('candidate', a.get('dedicated'))['skill_id']), **({'conditional_followup_skill_id':a['springfield_followup']['candidate']['skill_id']} if 'springfield_cycle' in a else {}),
                               **{ 'recipient_doll_id':team[e['recipient_id']-1] for e in a.get('events',[]) if e['event']==sf.OVERFLOW_SELECT },
                               **{ 'conditional_followup_recipient_doll_id':team[e['recipient_id']-1] for e in a.get('springfield_followup',{}).get('events',[]) if e['event']==sf.OVERFLOW_SELECT }) for a in scenario['rounds'][0]['actions']])
                if scenario['tololo_initial']:
                    row['tololo_initial']=deepcopy(scenario['tololo_initial'])
        except ValueError as exc:
            row.update(status='not_evaluated', reason=str(exc))
        return row
    def evaluate(team, budget, memo=None, store=False):
        if not auto_mechty_awaken or 1051 not in team:
            return evaluate_one(team, budget, bank, memo, store)
        # The per-team budget covers ALL schedules, not each schedule separately.
        # Fixed order and balanced allocation also apply during refinement.
        schedules = [None, *range(1, turns+1)]
        base, extra = divmod(budget, len(schedules))
        variants = []
        for j, awaken in enumerate(schedules):
            variant_bank = dict(bank)
            variant_bank[1051] = deepcopy(bank[1051])
            if awaken is not None:
                variant_bank[1051]['mechty_sleepwalking'].update(
                    assume_active_through_horizon=False, awaken_turn=awaken)
            variant_budget = base + (j < extra)
            r = evaluate_one(team, variant_budget, variant_bank, memo, store)
            variants.append((awaken, variant_budget, r))
        ranked_variants = [(a,r) for a,_,r in variants if r['status']=='ranked']
        failed = [(a,r) for a,_,r in variants if r['status'] not in ('ranked','no_complete_path')]
        winner = max(ranked_variants, key=lambda ar: ar[1]['expected_damage']) if ranked_variants else None
        # A replay failure is not a zero-damage path. Fail closed for the whole team.
        selected = dict(failed[0][1] if failed else winner[1] if winner else variants[0][2])
        statuses = Counter()
        for _,_,r in variants:
            statuses.update(r.get('status_counts',{}))
        caches = [r['replay_cache'] for _,_,r in variants if 'replay_cache' in r]
        if caches:
            selected['replay_cache'] = {key: (max if key.startswith('peak_') else sum)(c[key] for c in caches) for key in caches[0]}
        reuse = [r['refinement_path_reuse'] for _,_,r in variants if 'refinement_path_reuse' in r]
        if reuse:
            selected['refinement_path_reuse'] = {k:sum(x[k] for x in reuse) for k in reuse[0]}
        selected.pop('sampled_path_indices',None)  # indices are local to a schedule
        selected.update(
            auto_mechty_awaken=True,
            selected_awaken_turn=winner[0] if winner and not failed else None,
            best_awaken_turns=[a for a,r in ranked_variants if r['expected_damage']==winner[1]['expected_damage']] if winner and not failed else [],
            awakening_variants=[dict(awaken_turn=a, path_budget=b, **{k:r[k] for k in (
                'status','reason','diagnostics','expected_damage','declared_orders','evaluated_orders','ranked_orders',
                'status_counts','path_coverage_complete','sampled_path_indices','best_orders','refinement_path_reuse') if k in r}) for a,b,r in variants],
            declared_orders=sum(r.get('declared_orders',0) for _,_,r in variants),
            evaluated_orders=sum(r.get('evaluated_orders',0) for _,_,r in variants),
            ranked_orders=sum(r.get('ranked_orders',0) for _,_,r in variants),
            status_counts=dict(statuses),
            path_coverage_complete=all(r.get('path_coverage_complete',False) for _,_,r in variants) and not failed,
            path_search_mode='awakening_schedule_comparison')
        return selected
    results = []
    shortlist = []
    blocked_shortlist = []
    support_reserve = None
    for i in candidates:
        indices.append(i)
        memo = _PathRefinementMemo() if refine_top is not None else None
        row = evaluate(sorted(locked | set(_combination_at(values,size-len(locked),i))),path_budget,memo,True)
        results.append(row)
        if row['status']=='ranked':
            team_scores[i] = row['expected_damage']
            if memo is not None and (refine_total_budget is None or not row['path_coverage_complete']):
                shortlist.append((row, memo))
                shortlist.sort(key=lambda pair: pair[0]['expected_damage'], reverse=True)
                del shortlist[refine_top:]
                if refine_policy=='growth_diversity' and refine_top>1:
                    opportunities = _support_opportunities(row['doll_ids'], bank)
                    if opportunities and (support_reserve is None or row['expected_damage']>support_reserve[0]['expected_damage']):
                        support_reserve = (row, memo)
        elif (refine_total_budget is not None and row['status']=='no_complete_path'
              and not row['path_coverage_complete'] and not blocked_shortlist):
            blocked_shortlist.append((row, memo))
        del memo
    ranked = sorted((r for r in results if r['status']=='ranked'), key=lambda r: r['expected_damage'], reverse=True)
    best = [r['doll_ids'] for r in ranked if r['expected_damage']==ranked[0]['expected_damage']]
    finalists = []
    dynamic = {}
    if refine_total_budget is not None:
        if blocked_shortlist and (refine_top>1 or not shortlist):
            shortlist = shortlist[:refine_top-1] + blocked_shortlist
        reserved_team = None
        if refine_policy=='growth_diversity' and support_reserve is not None:
            # Protect the leader and the existing feasibility reservation. Never
            # add a new slot or replace a candidate when support is represented.
            if not any(_support_opportunities(r['doll_ids'], bank) for r,_ in shortlist):
                if len(shortlist)<refine_top:
                    shortlist.append(support_reserve)
                    reserved_team = support_reserve[0]['doll_ids']
                else:
                    replaceable = [i for i in range(1,len(shortlist)) if shortlist[i][0]['status']=='ranked']
                    if replaceable:
                        shortlist[replaceable[-1]] = support_reserve
                        reserved_team = support_reserve[0]['doll_ids']
        finalists, dynamic = _dynamic_refinement(shortlist, evaluate, path_budget,
                                                  refine_path_budget, refine_total_budget, refine_policy)
        if refine_policy=='growth_diversity':
            dynamic.update(policy=refine_policy, support_reserved_team=reserved_team,
                declared_support_opportunities=[dict(doll_ids=r['doll_ids'], edges=_support_opportunities(r['doll_ids'],bank)) for r,_ in shortlist])
        updated = {tuple(r['doll_ids']): r for r in finalists}
        combined = [updated.get(tuple(r['doll_ids']), r) for r in results]
        combined = sorted((r for r in combined if r['status']=='ranked'),
                          key=lambda r:r['expected_damage'], reverse=True)
        dynamic.update(combined_ranking=[r['doll_ids'] for r in combined],
            combined_best_teams=[r['doll_ids'] for r in combined if r['expected_damage']==combined[0]['expected_damage']],
            combined_ranked_scores=[dict(doll_ids=r['doll_ids'], expected_damage=r['expected_damage'],
                evaluated_orders=r['evaluated_orders'], path_coverage_complete=r['path_coverage_complete'],
                refined=tuple(r['doll_ids']) in updated) for r in combined])
    elif refine_top is not None:
        for previous, memo in shortlist:
            row = evaluate(previous['doll_ids'],refine_path_budget,memo)
            row['screening_expected_damage'] = previous['expected_damage']
            finalists.append(row)
    refined = sorted((r for r in finalists if r['status']=='ranked'),
                     key=lambda r:r['expected_damage'], reverse=True)
    return dict(scope=f'{turns}-turn partial direct-hit/explicit buff model; current account panels or synthetic panels. ' +
                      ('Optional Nikketa direct-hit fixed post-cast gain research; summon, extra action, passive and other effects omitted; not game-confirmed. ' if any(nk.FIELD in t for t in bank.values()) else '') +
                      ('Optional nominal Springfield overflow: legacy Tololo or explicit multi-recipient panels, partial healing triggers, whole-step additive hypothesis; not game-confirmed. ' if any(sf.OVERFLOW_FIELD in t for t in bank.values()) else '') +
                      ('Optional nominal Talis support: static maximum HP unless explicit friendship hypothesis, reviewed Tololo active water, or explicitly declared single direct ally water with multi hypothesis; not game-confirmed. ' if any(sf.TALIS_FIELD in t for t in bank.values()) else '') +
                      ('Optional nominal Springfield False Information: broken fixed target, after-hit grant, two-turn clock, additive vulnerability hypothesis; not game-confirmed. ' if any(sf.FIELD in t for t in bank.values()) else '') +
                      'Optional reviewed Tololo base-passive chains and direct ally water stacks (explicit buff counts, no automatic cooldowns or equipped keys), Makiatto chains and Qiongjiu basic/support and nominal Peritya normal/leap support gates, and opt-in Klukai single-target base Drift/recast (no additional cost hypothesis, primary support by default, opt-in recast support hypothesis), opt-in Klukai nominal counter cooldown (positive-hit hypothesis), optional isolated strong acid and explicit inter-turn nominal tick objective (fixed attack, surviving target, no final boundary; opt-in rank 3–5 toxic duration and rank-six single-target global projection and boundary stack grant, optional explicit final or provisional shared-panel forced burst and toxic cast bonus); opt-in Mechty dream/night immediate normal-cost burst or dream-basic followup, explicit dream-basic gain/crit and high-rank fixed/next-basic hypotheses (other effects omitted); opt-in sleepwalking drain, bonuses and auxiliary grenades (explicit final damage or provisional panel formula, opt-in positive grenade counter and area support in batch order, other secondary effects omitted), optional explicit sustained sleepwalking plus paid Night/Burst with one grenade batch and no duplicate dream bonuses; optional scheduled awakening in independent sleepwalking with no post-awakening drain/grenades and nominal movement only, optional bounded comparison of awakening schedules; no complete equipment effects, automatic range, other support automation, positioning or game-optimal claim.',
                event_limit=TEAM_EVENT_LIMIT, account_mode=account, auto_mechty_awaken=auto_mechty_awaken, team_size=size, turns=turns, turn_boundary=deepcopy(turn_boundary), required=sorted(locked), excluded=sorted(banned),
                candidate_teams=count, template_ready_teams=ready_count, missing_templates=missing,
                offset=offset, evaluated_teams=len(results), ranked_teams=len(ranked),
                next_offset=offset+len(results) if team_budget is None and offset+len(results)<ready_count else None,
                team_search_mode=('global_'+team_strategy if team_budget is not None else 'page'),
                evaluated_team_indices=indices, team_budget=team_budget, path_strategy=path_strategy,
                template_ready_selection_complete=(offset==0 and len(results)==ready_count),
                screening_evaluated_orders=sum(r.get('evaluated_orders',0) for r in results),
                refinement=dict(top=refine_top,path_budget=refine_path_budget,results=finalists,
                    ranking=[r['doll_ids'] for r in refined],
                    best_teams=[r['doll_ids'] for r in refined if r['expected_damage']==refined[0]['expected_damage']],
                    evaluated_orders=sum(r.get('evaluated_orders',0) for r in finalists),
                    **{('reused_prior_stage_orders' if dynamic else 'reused_screening_orders'):sum(r.get('refinement_path_reuse',{}).get('reused_paths',0) for r in finalists)},
                    newly_evaluated_orders=sum(r.get('refinement_path_reuse',{}).get('newly_evaluated_paths',0) for r in finalists),
                    avoided_logical_replay_requests=sum(r.get('refinement_path_reuse',{}).get('avoided_logical_replay_requests',0) for r in finalists),
                    not_refined_ranked_teams=sum(not any(f['doll_ids']==r['doll_ids'] for f in finalists) for r in ranked),
                    **dynamic, scope='shortlist_only_not_global_optimum') if refine_top is not None else None,
                candidate_coverage_complete=(offset==0 and len(ranked)==count and all(r['path_coverage_complete'] for r in ranked)),
                team_coverage_complete=(offset==0 and len(ranked)==count),
                path_budget=path_budget,
                ranking_scope='partial_path_comparison' if any(not r.get('path_coverage_complete',False) for r in ranked) else 'declared_paths_in_selected_teams' if team_budget is not None else 'declared_paths_on_page',
                best_teams_on_page=best, ranking=[r['doll_ids'] for r in ranked], results=results)
