"""Rank-bound displayed mechanics; explicit observations, not game execution."""
from decimal import Decimal, localcontext

from ..combat_scenarios import _hit, _panel, _EFFECTS
from ..combat_formula_research import _number
from .profile import _identity, _rank_catalog
from .receipts import potential_replay, support_replay, fixed_splash, _events
from .direct_receipts import direct_receipts, affine_receipts, summon_replay
from .active_buffs import active_buff_replay
from .buff_receipts import skill_links, buff_receipts, shield_receipts, buff_quantity_formula
from .sentinel_makiatto import resource_observations, defensive_observations
from .makiatto_imprint import imprint_observations, key_observations
from .makiatto_pro import pro_observations
from .makiatto_ice import ice_observations
from .makiatto_sequence import sequence_observations
from .makiatto_trials import repeated_observations
from .alva_ultimate import ultimate_observations
from .alva_attacks import echo_observations, direct_attack_observations
from .springfield_overflow import overflow_observations
from .springfield_talis import talis_observations, water_observations
from .springfield_cycle import cycle_observations
from .tololo_leap_one import leap_one_observations
from .tololo_keys import tololo_key_observations
from .klukai_acid import acid_observations
from .klukai_chain import chain_observations
from .klukai_key_cycle import key_cycle_observations
from .klukai_extensions import passive_observations, precision_observations
from .klukai_resources import resource_observations as klukai_resource_observations, drift_observations
from .tololo_starlight import starlight_observations, ultimate_cooldown_observations


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label}: {low}~{high} 정수 필요')
    return value


def _shape(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError('인형 고유 상태 입력 항목 오류')


def _critical_chain(module, allowed, state, rank):
    _shape(state, ('skill_id', 'panel', 'hits'))
    sid = state['skill_id']
    if type(sid) is not int or sid not in allowed or sid not in module.SKILL_CRITICAL_CHAINS:
        raise ValueError('현재 돌파의 검토된 치명 연계 스킬 필요')
    first, second, bonus, rate, critical, source = module.SKILL_CRITICAL_CHAINS[sid]
    panel = _panel(state['panel'])
    hits = state['hits']
    if not isinstance(hits, list) or len(hits) != (2 if second else 1):
        raise ValueError('확인된 구성별 타격 입력 필요')
    for hit in hits:
        _shape(hit, ('target_defense', 'weakness_count', 'cover_multiplier', 'effects'))
        _shape(hit['effects'], _EFFECTS)
    def calculate(index, coefficient, rate_bonus=0, critical_bonus=0):
        hit = hits[index]
        effects = dict(hit['effects'])
        effects['crit_rate_bonus_pp'] = _number(effects['crit_rate_bonus_pp'], '기타 치명률') + Decimal(rate_bonus)/10
        effects['crit_damage_bonus_pp'] = _number(effects['crit_damage_bonus_pp'], '기타 치명 피해') + Decimal(critical_bonus)/10
        common = {k: hit[k] for k in ('target_defense', 'weakness_count', 'cover_multiplier')}
        values = _hit(panel, dict(common, skill_multiplier=Decimal(coefficient)/1000), effects)
        return {k: values[k] for k in ('normal_hit', 'critical_hit', 'expected_damage', 'critical_probability_used')}
    with localcontext() as ctx:
        ctx.prec = 256
        first_hit = calculate(0, first, critical_bonus=bonus)
        result = dict(first_hit=first_hit, source_buff_id=source, expected_total=first_hit['expected_damage'])
        if second:
            ordinary = calculate(1, second)
            boosted = calculate(1, second, rate, critical)
            p = first_hit['critical_probability_used']
            second_expected = (1-p)*ordinary['expected_damage'] + p*boosted['expected_damage']
            result.update(second_if_first_normal=ordinary, second_if_first_critical=boosted,
                          expected_second=second_expected, expected_total=first_hit['expected_damage']+second_expected)
    return result


def _stack_replay(module, allowed, state, rank, *, _previous=None):
    _shape(state, ('ordinary', 'permanent', 'events'))
    rules = module.STACK_MECHANICS
    ultimate = next(iter(set(rules['ultimate']) & allowed))
    cap = rules['ultimate'][ultimate]
    ordinary_cap = rules['ordinary_cap']
    ordinary = _integer(state['ordinary'], 0, ordinary_cap, '일반 스택')
    permanent = _integer(state['permanent'], 0, cap, '영구 스택')
    traces = []
    point_gain = 0
    if _previous is not None:
        ordinary, permanent = _previous['ordinary'], _previous['permanent']
        traces = list(_previous['events'])
        point_gain = _previous['nominal_point_gain']
    for event in _events(state['events'], _prefix_count=len(traces),
                         _last=traces[-1]['occurrence'] if traces else 0):
        kind = event.get('event')
        occurrence = event['occurrence']
        previous = (ordinary, permanent)
        ordinary_gain = permanent_gain = consumed = nominal_points = 0
        if kind == 'confirmed_action_start':
            _shape(event, ('event', 'occurrence'))
            ordinary_gain = nominal_points = 1
        elif kind == 'confirmed_stack_skill':
            _shape(event, ('event', 'occurrence', 'skill_id'))
            sid = event['skill_id']
            if type(sid) is not int or sid not in allowed or sid not in rules['gain_skill']:
                raise ValueError('현재 돌파의 스택 획득 스킬 필요')
            ordinary_gain = rules['gain_skill'][sid]
        elif kind == 'confirmed_ultimate':
            _shape(event, ('event', 'occurrence', 'skill_id'))
            if type(event['skill_id']) is not int or event['skill_id'] != ultimate:
                raise ValueError('현재 돌파의 결전기 필요')
            # Permanent and ordinary counts both appear in the source helper;
            # the exact cooldown snapshot is not yet certified. Only replay consumption.
            consumed = ordinary
            ordinary = 0
            permanent_gain = 1
        elif kind == 'confirmed_enemy_death':
            _shape(event, ('event', 'occurrence'))
            if ultimate != rules['death_gain_skill']:
                raise ValueError('적 사망 영구 스택 규칙 미지원 돌파')
            permanent_gain = 1
        else:
            raise ValueError('검토되지 않은 고유 스택 이벤트')
        ordinary = min(ordinary_cap, ordinary+ordinary_gain)
        permanent = min(cap, permanent+permanent_gain)
        total = ordinary + permanent
        bonus = module.displayed_stack_bonus_permille(rank, ordinary, permanent)
        point_gain += nominal_points
        traces.append(dict(event=kind, occurrence=occurrence, ordinary_before=previous[0], permanent_before=previous[1],
                           ordinary_after=ordinary, permanent_after=permanent, ordinary_consumed=consumed,
                           nominal_point_gain=nominal_points, total_stacks=total,
                           displayed_damage_bonus_percent=Decimal(bonus)/10))
    return dict(ordinary=ordinary, permanent=permanent, ordinary_cap=ordinary_cap, permanent_cap=cap,
                events=traces, nominal_point_gain=point_gain)


def _recast_eligibility(module, allowed, state, rank):
    _shape(state, ('skill_id', 'hit_count', 'kill_count', 'boss_hit', 'recast_used'))
    sid = state['skill_id']
    if type(sid) is not int or sid not in allowed or sid not in module.SKILL_RECAST_ELIGIBILITY:
        raise ValueError('현재 돌파의 재시전 규칙 필요')
    child, mode, threshold, step, cap, cover_ignore = module.SKILL_RECAST_ELIGIBILITY[sid]
    hits = _integer(state['hit_count'], 0, 64, '명중 대상 수')
    kills = _integer(state['kill_count'], 0, hits, '처치 대상 수')
    boss, used = state['boss_hit'], state['recast_used']
    if type(boss) is not bool or type(used) is not bool or (boss and not hits):
        raise ValueError('보스 명중 또는 재시전 상태 오류')
    condition = kills >= threshold if mode == 'kills' else hits >= threshold or boss
    bonus = cap if boss else min(cap, step*hits)
    return dict(skill_id=sid, child_skill_id=child, raw_coefficient=1000,
                displayed_damage_bonus_percent=Decimal(bonus)/10,
                condition_met=condition, recast_available=condition and not used,
                recast_limit=1, cover_ignore_displayed=cover_ignore)


def _advance_dedicated_receipts(*, revision, doll_id, rank, mechanic, state, previous):
    """Private continuation of a validated same-unit, same-rank receipt stream.

    Only the owning team replay supplies previous state; public mechanic input
    remains full-history only. The transition and receipt rules are shared.
    """
    module = _identity(revision, doll_id, rank)
    grades, _ = _rank_catalog()
    allowed = {r['skill_id'] for r in grades[doll_id, rank]}
    if doll_id == 1027 and mechanic == 'support_replay':
        return support_replay(module, allowed, state, rank, _previous=previous)
    if doll_id == 1025 and mechanic == 'potential_replay':
        return potential_replay(module, allowed, state, rank, _previous=previous)
    if doll_id == 1032 and mechanic == 'stack_replay':
        return _stack_replay(module, allowed, state, rank, _previous=previous)
    raise ValueError('전용 원장 증분 재생 대상 오류')


def resolve_doll_mechanics(*, revision, doll_id, rank, mechanic, state):
    """Run one reviewed doll mechanic against explicit state, with strict rank binding."""
    module = _identity(revision, doll_id, rank)
    grades, _ = _rank_catalog()
    allowed = {r['skill_id'] for r in grades[doll_id, rank]}
    handlers = {'critical_chain': ('SKILL_CRITICAL_CHAINS', _critical_chain),
                'stack_replay': ('STACK_MECHANICS', _stack_replay),
                'recast_eligibility': ('SKILL_RECAST_ELIGIBILITY', _recast_eligibility),
                'potential_replay': ('POTENTIAL_REPLAY', potential_replay),
                'support_replay': ('SUPPORT_REPLAY', support_replay),
                'fixed_splash': ('FIXED_SPLASH', fixed_splash),
                'direct_receipts': ('DIRECT_RECEIPTS', direct_receipts),
                'affine_receipts': ('AFFINE_RECEIPTS', affine_receipts),
                'summon_replay': ('SUMMON_REPLAY', summon_replay),
                'skill_links': ('SKILL_REFERENCE_NODES', skill_links),
                'buff_receipts': ('SKILL_REFERENCE_NODES', buff_receipts),
                'shield_receipts': ('SHIELD_RECEIPTS', shield_receipts),
                'buff_quantity_formula': ('BUFF_QUANTITY_FORMULAS', buff_quantity_formula),
                'active_buff_replay': ('SKILL_REFERENCE_NODES', active_buff_replay),
                'makiatto_resource_observations': ('RESOURCE_OBSERVATIONS', resource_observations),
                'makiatto_defensive_observations': ('DEFENSIVE_OBSERVATIONS', defensive_observations),
                'makiatto_imprint_observations': ('IMPRINT_OBSERVATIONS', imprint_observations),
                'makiatto_key_observations': ('KEY_OBSERVATIONS', key_observations),
                'makiatto_pro_observations': ('PRO_OBSERVATIONS', pro_observations),
                'makiatto_ice_observations': ('ICE_OBSERVATIONS', ice_observations),
                'makiatto_sequence_observations': ('SEQUENCE_OBSERVATIONS', sequence_observations),
                'makiatto_repeated_observations': ('SEQUENCE_OBSERVATIONS', repeated_observations),
                'alva_ultimate_observations': ('ULTIMATE_OBSERVATIONS', ultimate_observations),
                'alva_echo_observations': ('ULTIMATE_OBSERVATIONS', echo_observations),
                'alva_direct_attack_observations': ('ULTIMATE_OBSERVATIONS', direct_attack_observations),
                'springfield_overflow_observations': ('OVERFLOW_OBSERVATIONS', overflow_observations),
                'springfield_talis_observations': ('TALIS_OBSERVATIONS', talis_observations),
                'springfield_water_observations': ('FALSE_INFO_OBSERVATIONS', water_observations),
                'springfield_cycle_observations': ('TALIS_OBSERVATIONS', cycle_observations),
                'klukai_resource_observations': ('SKILL_RECAST_ELIGIBILITY', klukai_resource_observations),
                'klukai_drift_observations': ('SKILL_RECAST_ELIGIBILITY', drift_observations),
                'klukai_acid_observations': ('SKILL_RECAST_ELIGIBILITY', acid_observations),
                'klukai_chain_observations': ('SKILL_RECAST_ELIGIBILITY', chain_observations),
                'klukai_key_cycle_observations': ('SKILL_RECAST_ELIGIBILITY', key_cycle_observations),
                'klukai_passive_observations': ('SKILL_RECAST_ELIGIBILITY', passive_observations),
                'klukai_precision_observations': ('SKILL_RECAST_ELIGIBILITY', precision_observations),
                'tololo_leap_one_observations': ('POTENTIAL_REPLAY', leap_one_observations),
                'tololo_key_observations': ('POTENTIAL_REPLAY', tololo_key_observations),
                'tololo_starlight_observations': ('POTENTIAL_REPLAY', starlight_observations),
                'tololo_ultimate_cooldown_observations': ('SKILL_RECAST_RULES', ultimate_cooldown_observations)}
    if not isinstance(mechanic, str) or mechanic not in handlers:
        raise ValueError('검토되지 않은 인형 메커니즘')
    field, handler = handlers[mechanic]
    if not getattr(module, field, None):
        raise ValueError('해당 인형의 검토된 메커니즘 없음')
    result = handler(module, allowed, state, rank)
    return dict(revision=revision, doll_id=doll_id, rank=rank, mechanic=mechanic, result=result,
                scope='explicit observed state and displayed partial rules; no automatic cast, target selection, key variant substitution or game damage proof')
