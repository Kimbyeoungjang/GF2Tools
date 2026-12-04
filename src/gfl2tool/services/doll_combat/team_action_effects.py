"""Local action hit confirmations, shared by the search and sequence adapters.

No activation inference: a receipt describes the exact hit and supplied state.
Optional receipts may be skipped only when the corresponding conditional hit
was itself skipped by the existing support/recast validator.
"""
from copy import deepcopy
from .receipts import _shape, _int
from .peritya_support import ROSTER_SUPPORT_EVENT
from .buff_receipts import _nonnegative

HIT_OBSERVATIONS = {
    'team_key_hit': ('confirmations', 'guard_state'),
    'team_ally_key_hit': ('receipts', 'confirmed_no_overlap'),
    'team_equipment_hit': ('state', 'confirmed_no_overlap'),
    'team_phenomenon_hit': ('state', 'own_states', 'receipts', 'confirmed_no_overlap'),
    'stability_hit': ('command_index', 'current_after', 'broken_after'),
    'enemy_hit_observed': ('target_id', 'hp_lost', 'shield_consumed'),
    'remolding_first_damage': ('confirmed_eligible',),
    'remolding_attack': ('confirmed_eligible','attack'),
    'phenomenon_critical_stability': ('skill_id','target_id','critical_confirmed'),
}
OPTIONAL_HITS = frozenset(('qiongjiu_support_if_available', 'klukai_recast_hit_if_available', ROSTER_SUPPORT_EVENT))


def hit_observation_fields(observation):
    if not isinstance(observation, dict) or not isinstance(observation.get('event'), str):
        raise ValueError('타격 효과 확인 형식 오류')
    kind = observation['event']
    if kind not in HIT_OBSERVATIONS:
        raise ValueError('검토된 타격 효과 확인 필요')
    extra = ('aura_providers',) if kind == 'team_equipment_hit' and 'aura_providers' in observation else ()
    if 'derive_observed' in observation:
        if kind not in ('team_key_hit', 'team_equipment_hit', 'team_phenomenon_hit') or observation['derive_observed'] is not True:
            raise ValueError('관측 상태 자동 연결 true 필요')
        extra += ('derive_observed',)
    if kind in ('remolding_first_damage','remolding_attack') and observation.get('confirmed_eligible') is not True:
        raise ValueError('리몰딩 발동 명시 확인 필요')
    if kind == 'enemy_hit_observed':
        _int(observation.get('target_id'), 1, 1000000, '적 대상')
        if 'damage_offered' in observation:
            extra += ('damage_offered',)
            _nonnegative(observation['damage_offered'], '상한 적용 전 관측 피해량')
        for field in ('hp_lost', 'shield_consumed'):
            _nonnegative(observation.get(field), field)
    if kind=='phenomenon_critical_stability':
        _int(observation.get('skill_id'),1,1000000000,'현상 스킬')
        _int(observation.get('target_id'),1,1000000,'현상 대상')
        if observation.get('critical_confirmed') is not True:
            raise ValueError('치명 발동 명시 확인 필요')
    return ('event',) + HIT_OBSERVATIONS[kind] + extra


def validate_hit_observations(observations):
    if not isinstance(observations, list) or len(observations) > len(HIT_OBSERVATIONS):
        raise ValueError('타격별 확인 효과 목록 필요')
    seen = set()
    for row in observations:
        _shape(row, hit_observation_fields(row))
        if row['event'] in seen:
            raise ValueError('타격별 효과 중복 확인 금지')
        seen.add(row['event'])


def validate_observed_followup_hits(event):
    """Actual callback/summon attacks only support linked enemy loss receipts."""
    observations = event.get('hit_observations', [])
    validate_hit_observations(observations)
    if any(o['event'] != 'enemy_hit_observed' or o['target_id'] != event.get('target_id')
           for o in observations):
        raise ValueError('관측 후속 공격에는 동일 적 체력/보호막 관측만 지원')


def bind_hit_observation(observation, hit_occurrence, unit, occurrence):
    _shape(observation, hit_observation_fields(observation))
    item = dict(deepcopy(observation), occurrence=occurrence)
    if item['event'] in ('remolding_first_damage','remolding_attack'):
        trigger = 'eligible_first_damage' if item['event']=='remolding_first_damage' else 'eligible_attack'
        item.update(event='team_remolding_event',unit_id=unit,source_occurrence=hit_occurrence,trigger=trigger)
    elif item['event']=='phenomenon_critical_stability':
        item.update(event='team_phenomenon_event',unit_id=unit,hit_occurrence=hit_occurrence)
    elif item['event'] in ('stability_hit', 'enemy_hit_observed'):
        item['trigger_hit'] = hit_occurrence
    else:
        item.update(unit_id=unit, hit_occurrence=hit_occurrence)
    return item


def compile_hit_observations(observations, hit_occurrence, unit, previous, *, optional=False):
    validate_hit_observations(observations)
    return [dict(event='optional_hit_observation', occurrence=previous+i, hit_occurrence=hit_occurrence,
                 observation=deepcopy(row)) if optional else bind_hit_observation(row, hit_occurrence, unit, previous+i)
            for i,row in enumerate(observations,1)]
