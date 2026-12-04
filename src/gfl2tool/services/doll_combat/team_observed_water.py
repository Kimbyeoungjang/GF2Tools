"""Opt-in shared observation clock for reviewed Tololo and Springfield paths.

The two validators retain their own rules; only explicit same-battle event IDs
are joined. Enemy continuity and automatic cross-character effects are not inferred.
"""
from fractions import Fraction

from .receipts import _shape, _events, _int
from .team_observed_springfield import springfield_report, _receipt_index
from .team_sequence import SEQUENCE_MODEL
from .team_water_support import water_candidates
from .team_water_leap import leap_links
from .team_water_starlight import starlight_links
from .team_water_summon_support import summon_support_links
from .team_water_cooldown import cooldown_clock


_ALLOWED = {'confirmed_turn_start', 'tololo_battle_start', 'tololo_action_start', 'tololo_attack', 'tololo_water_stack'}


def _clock(sf, other, events):
    left = {c['occurrence']: c for c in sf['checkpoints']}
    right = {c['occurrence']: c for c in other['checkpoints']}
    l, r = left[0], right[0]
    checkpoints = []
    for n in sorted(left.keys() | right.keys() | events.keys()):
        l = left.get(n, l)
        r = right.get(n, r)
        checkpoints.append(dict(occurrence=n, turn=max(l['turn'], r['turn']),
            event=left[n]['event'] if n in left else events[n]['event'],
            resources=dict(springfield=l['resources'], tololo=r['resources']['tololo']),
            active_buffs=r['active_buffs'], springfield_effects=l['springfield_effects']))
    return dict(available=True, checkpoints=checkpoints, final_context_occurrence=checkpoints[-1]['occurrence'],
                full_state_confirmed=False, automatic_tick=False,
                scope='Explicit shared observation IDs; independent validated resource streams, not automatic execution.')


def water_report(revision, scenario, sequence_report):
    _shape(scenario, ('springfield', 'tololo', 'shared_clock_observed'))
    if scenario['shared_clock_observed'] is not True:
        raise ValueError('동일 전투 시간축 관측 필요')
    sf = scenario['springfield']
    side = scenario['tololo']
    _shape(side, ('tololo_initial', 'events', 'damage_receipts') + tuple(k for k in ('water_effect_observations','leap_one_observations','starlight_observations','cooldown_observations') if k in side))
    report = springfield_report(revision, sf)
    roster = {m['unit_id']: m for m in report['members']}
    provider = sf['state']['provider_id']
    if len(roster) != 2 or any(m['doll_id'] != 1025 for u, m in roster.items() if u != provider):
        raise ValueError('스프링필드·토로로 2인 관측 필요')
    unit = next(u for u in roster if u != provider)
    raw = {e['occurrence']: e for e in sf['state']['events']}
    events = list(_events(side['events']))
    other = {e['occurrence']: e for e in events}
    if any(e['event'] not in _ALLOWED for e in events):
        raise ValueError('검토된 토로로 전투 시작/행동/공격 경로만 지원')
    left_turns = {n: e['receipt']['turn'] for n, e in raw.items() if e['event']=='talis' and e['receipt']['event']=='turn_start'}
    right_turns = {n: e['turn'] for n, e in other.items() if e['event']=='confirmed_turn_start'}
    if not left_turns or left_turns != right_turns or set(raw) & set(other) != set(left_turns):
        raise ValueError('공통 턴 시작 또는 발생 번호 충돌')
    # Own action clocks cannot overlap. A Talis callback can occur during either clock.
    open_sf = open_t = False
    sf_context = {c['occurrence']: c for c in report['observed_context']['checkpoints']}
    for n in sorted(set(raw) | set(other)):
        kind = raw.get(n, {}).get('event')
        tkind = other.get(n, {}).get('event')
        if kind == 'action_start':
            if open_t:
                raise ValueError('토로로 행동 중 스프링필드 행동 시작')
            open_sf = True
        elif kind == 'action_end':
            open_sf = False
        if tkind == 'tololo_action_start':
            if open_sf:
                raise ValueError('스프링필드 행동 중 토로로 행동 시작')
            open_t = True
        elif tkind == 'tololo_attack':
            open_t = False
        if n in left_turns:
            previous = sf_context[max(k for k in sf_context if k < n)]
            if open_sf or open_t or previous['resources']['extra_action_pending']:
                raise ValueError('진행 중 또는 대기 행동의 턴 변경')
    # A stack is explicitly linked to a real, positive allied water hit, never a nominal basis.
    sf_hits = {(h['occurrence'], h['target_id']): h for h in report['hits']}
    external, normalized, stack_links = {}, [], []
    for e in events:
        if e['event'] != 'tololo_water_stack':
            normalized.append(e)
            continue
        _shape(e, ('event','occurrence','unit_id','trigger_hit','trigger_target_id'))
        n = e['occurrence']
        source_id = _int(e['trigger_hit'], 1, n-1, '탁류 원인 공격')
        target = _int(e['trigger_target_id'], 1, 1000000, '탁류 원인 대상')
        h = sf_hits.get((source_id,target))
        turn = sf_context[max(k for k in sf_context if k < n)]['turn']
        if (e['unit_id'] != unit or h is None or h['turn'] != turn or not turn or source_id in external or
                h['event'] not in ('springfield_direct','talis_counter','talis_support','eagle_peck') or
                h['skill_id'] == 10470101 or h['exact_applied_damage'] is None or Fraction(h['exact_applied_damage']) <= 0):
            raise ValueError('동일 턴 스프링필드 탁류 실피해와 스택 연결 필요; 공격당 중복 금지')
        if Fraction(sf_context[max(k for k in sf_context if k < n)]['springfield_effects']['allies'][str(unit)]['hp']) == 0:
            raise ValueError('사망 토로로 스택 관측 미지원')
        external[source_id] = dict(turn=turn, hit=dict(attacker_id=provider, element='water'))
        normalized.append({k:v for k,v in e.items() if k != 'trigger_target_id'})
        stack_links.append(dict(occurrence=n,trigger_occurrence=source_id,target_id=target,recipient_id=unit,
                                source_event=h['event'],trigger_identity_verified=True))
    tr = sequence_report(revision, dict(members=report['members'], model=SEQUENCE_MODEL,
        tololo_initial=side['tololo_initial'], events=normalized), external_water=external)
    indexed = _receipt_index(side['damage_receipts'])
    hits = {}
    for hit in tr['hits']:
        n, target = hit['occurrence'], hit['target_id']
        if hit['unit_id'] != unit or target in roster or hit['event'] != 'tololo_attack':
            raise ValueError('토로로 적 대상 공격 필요')
        previous = sf_context[max(k for k in sf_context if k < n)]
        if Fraction(previous['springfield_effects']['allies'][str(unit)]['hp']) == 0:
            raise ValueError('사망 토로로 공격 미지원')
        receipt = indexed.pop((n,target),None)
        if receipt is not None:
            hp, shield, offered = receipt
            hit.update(hit_status='observed',exact_hp_lost=str(hp),exact_shield_consumed=str(shield),
                       exact_applied_damage=str(hp+shield),exact_observed_offered=None if offered is None else str(offered))
        hits[n] = hit
    if indexed:
        raise ValueError('토로로 공격과 연결되지 않은 피해 관측')
    links, used = [], set()
    for hit in report['hits']:
        if hit['event'] != 'talis_support':
            continue
        n = hit['occurrence']
        trigger = raw[n]['receipt']
        source = hits.get(trigger['trigger_id'])
        if (source is None or source['occurrence'] >= n or source['turn'] != hit['turn'] or
                source['target_id'] != hit['target_id'] or trigger['recipient_id'] != unit or
                other[source['occurrence']]['hit']['element'] != 'water' or
                source['exact_applied_damage'] is None or Fraction(source['exact_applied_damage']) <= 0 or
                source['occurrence'] in used or other[source['occurrence']]['target_killed']):
            raise ValueError('동일 턴 토로로 탁류 액티브 실제 피해와 타리스 지원 연결 필요')
        # The tracked instance must already exist at the triggering attack.
        # No replacement or retarget is allowed between source and callback.
        lifecycle = [e for k,e in raw.items() if k<n and e['event']=='talis' and e['receipt']['event'] in ('summon','remove','retarget')]
        if not lifecycle or lifecycle[-1]['occurrence'] >= source['occurrence']:
            raise ValueError('원인 공격과 타리스 사이의 소환/추적 상태 변경')
        active = sf_context[max(k for k in sf_context if k < source['occurrence'])]['springfield_effects']['talis']
        if active is None or active['tracked_target_id'] != source['target_id']:
            raise ValueError('원인 공격 시 활성 타리스 추적 대상 필요')
        used.add(source['occurrence'])
        link = dict(trigger_occurrence=source['occurrence'], support_occurrence=n, recipient_id=unit,
                    target_id=source['target_id'], skill_id=source['skill_id'], trigger_identity_verified=True)
        links.append(link)
        hit['talis_trigger_link'] = link
    for candidate in report['support_observations']['springfield_damage_candidates']:
        if candidate.get('source_kind') != 'external':
            continue
        n = candidate['hit_id']
        source = hits.get(n)
        if (source is None or n >= candidate['occurrence'] or source['target_id'] != candidate['target_id'] or
                candidate['recipient_id'] != unit or candidate['element'] != other[n]['hit']['element'] or
                source['exact_observed_offered'] is None or Fraction(source['exact_observed_offered']) != Fraction(candidate['exact_observed_damage'])):
            raise ValueError('토로로 지원 피해 비교의 공격 출처/상한 전 피해 불일치')
        records = [e for k,e in raw.items() if k<n and e.get('recipient_id')==unit and e['event'] in ('overflow','overflow_grant','overflow_remove')]
        if not records or records[-1]['event']!='overflow' or records[-1]['occurrence'] != candidate['record_occurrence'] or records[-1]['instance_id'] != candidate['instance_id']:
            raise ValueError('타격 직전 넘치는 보살핌 기록 불일치')
        candidate['source_identity_verified'] = True
        source['springfield_support_candidate'] = candidate
    report['hits'] = sorted(report['hits']+tr['hits'],key=lambda h:(h['occurrence'],h['hit_index']))
    context = _clock(report['observed_context'],tr['observed_context'],other)
    if 'starlight_observations' in side:
        occupied = set()
        occupied.update(e['occurrence'] for e in side.get('leap_one_observations', {}).get('events', []))
        summon_hits, snapshots, starlight = starlight_links(revision,side['starlight_observations'],unit,roster[unit]['rank'],hits,raw,other,left_turns,sf_context,occupied)
        report['hits'] = sorted(report['hits']+summon_hits,key=lambda h:(h['occurrence'],h['hit_index']))
        report['support_observations']['tololo_starlight'] = starlight
        report['support_observations']['springfield_summon_support_links'] = summon_support_links(raw,sf_context,summon_hits,starlight,report['support_observations']['springfield_damage_candidates'])
        previous, summon_state = None, None
        points = {c['occurrence']:c for c in context['checkpoints']}
        merged = []
        for n in sorted(points.keys() | snapshots.keys()):
            if n in points:
                previous = points[n]
            if n in snapshots:
                summon_state = snapshots[n]
            checkpoint = dict(previous,occurrence=n,tololo_starlight=summon_state)
            if n not in points:
                checkpoint['event'] = 'tololo_starlight_observation'
            merged.append(checkpoint)
        context['checkpoints'] = merged
        context['final_context_occurrence'] = merged[-1]['occurrence']
    for hit in report['hits']+report['non_hit_damage']:
        hit['pre_event_context_occurrence'] = max(c['occurrence'] for c in context['checkpoints'] if c['occurrence']<hit['occurrence'])
    contexts = {c['occurrence']:c for c in context['checkpoints']}
    for link in stack_links:
        n = link['occurrence']
        before = contexts[max(k for k in contexts if k < n)]['resources']['tololo'][unit]['stacks']
        after = contexts[n]['resources']['tololo'][unit]['stacks']
        link.update(stacks_before=before,stacks_after=after,actual_stack_increase=after-before)
    water = water_candidates(side.get('water_effect_observations', []), hits, other, sf_context, sf['rank'])
    report['support_observations']['tololo_water_stack_links'] = stack_links
    report['support_observations']['springfield_water_candidates'] = water
    if 'leap_one_observations' in side:
        report['support_observations']['tololo_leap_one_links'] = leap_links(revision, side['leap_one_observations'], unit, provider, roster[unit]['rank'], sf_hits, hits, other, raw, left_turns)
    if 'cooldown_observations' in side:
        cooldown, snapshots = cooldown_clock(side['cooldown_observations'],roster[unit]['rank'],other,left_turns,report['support_observations'].get('tololo_leap_one_links',[]))
        report['support_observations']['tololo_cooldown_clock'] = cooldown
        points = {c['occurrence']:c for c in context['checkpoints']}
        previous, cooldown_state = None, None
        merged = []
        for n in sorted(points.keys() | snapshots.keys()):
            previous = points.get(n,previous)
            cooldown_state = snapshots.get(n,cooldown_state)
            checkpoint = dict(previous,occurrence=n,tololo_cooldowns=cooldown_state)
            if n not in points:
                checkpoint['event'] = 'tololo_cooldown_observation'
            merged.append(checkpoint)
        context['checkpoints'] = merged
        context['final_context_occurrence'] = merged[-1]['occurrence']
        for hit in report['hits']+report['non_hit_damage']:
            hit['pre_event_context_occurrence'] = max(c['occurrence'] for c in merged if c['occurrence']<hit['occurrence'])
    report['observed_context'] = context
    report['source_model'] = 'springfield_tololo_shared_observed'
    report['resource_by_unit'][unit] = tr['resource_by_unit'][unit]
    report['damage_coverage_by_unit'][unit] = 'tololo_reviewed_recorded_path_only'
    report['support_observations']['talis_trigger_links'] = links
    flags = set(report['coverage_flags']) - {'springfield_only_damage_path'}
    flags.update(('shared_clock_observed','tololo_cross_water_stack_partial','enemy_continuity_unavailable'))
    if 'leap_one_observations' in side:
        flags.add('tololo_leap_one_isolated_observed')
    if 'starlight_observations' in side:
        flags.add('tololo_starlight_observed_partial')
    if 'cooldown_observations' in side:
        flags.add('tololo_cooldown_continuity_observed')
    if not stack_links:
        flags.add('tololo_cross_water_stack_unmodeled')
    if any(h['event']=='talis_counter' for h in report['hits']):
        flags.add('talis_counter_source_unverified')
    if any(e['event'] in ('eagle_wet','eagle_summon_bonus') for e in raw.values()):
        flags.add('external_summon_source_coverage_partial')
    if 'pending_followup' in tr['coverage_flags']:
        flags.add('pending_followup')
    for field,flag in (('exact_applied_damage','missing_applied_damage'),('exact_observed_offered','missing_offered_damage')):
        if any(h[field] is None for h in report['hits']+report['non_hit_damage']):
            flags.add(flag)
    report['coverage_flags'] = sorted(flags)
    return report
