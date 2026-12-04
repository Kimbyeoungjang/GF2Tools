"""Cross-ledger Makiatto receipts, with explicit enemy actions and no auto triggers."""
from fractions import Fraction
from .receipts import _shape, _int, _bool, _events
from .makiatto_imprint import imprint_observations
from .makiatto_ice import ice_observations
from .support_alva import ALLY_ICE_FIELD
from .makiatto_chain import chain_hit
from .makiatto_alva import (FIELD as ALVA_SNAPSHOT, support_proof, compare_chain_support,
                            AlvaBridge, ALVA_EVENTS, damage_observation, compare_hit_damage)
from .makiatto_vitals import Vitals, VITAL_EVENTS
from .makiatto_targets import TargetLedger, STATE_FIELD
from .makiatto_ultimate import UltimateBridge
from .alva_cycle import AlvaCycle, EVENTS as ALVA_CYCLE_EVENTS
from .alva_ally_stability import AllyStability, EVENTS as ALLY_STABILITY_EVENTS
from .ally_survival import AllySurvival
from .pair_observed_context import PairClock
from .alva_keys import FIELD as ATTACK_KEY, project_attack, preserve_baseline, leap_ally, validate_shield_key
from .alva_summon import ThornLedger, EVENTS as THORN_EVENTS
from .sentinel_makiatto import (
    observed_ambush, AMBUSH_EVENT, AMBUSH_SKILL, AMBUSH_EFFECT_FIELD,
)


def sequence_observations(module, allowed, state, rank):
    _shape(state, ('owner_id', 'key_ids', 'events') + (('vitals',) if isinstance(state,dict) and 'vitals' in state else ()))
    owner = _int(state['owner_id'], 1, 1000000, '마키아토 ID')
    keys = state['key_ids']
    if (not isinstance(keys, list) or any(type(k) is not int for k in keys)
            or len(keys) != len(set(keys)) or not set(keys) <= {203401,203402,203403,203404,203405,921034,92103401}
            or not {921034,92103401} <= set(keys)):
        raise ValueError('각인 및 도약키 장착 관측 필요')
    vitals = Vitals(module, allowed, rank, owner, keys, state['vitals']) if 'vitals' in state else None
    imprint_events, ice_events, hits, rows = [], [], [], []
    actions, stack, ice_ended = {}, [], set()
    consumed_immediate, confirmed_hits = set(), {}
    last_attack_occurrence = None
    turn = 0
    pending_chain = None
    last_chain_hit = None
    occupancy = None
    alva_bridge = AlvaBridge(owner)
    ambush_damage = {}
    targets = TargetLedger()
    ultimate = UltimateBridge(alva_bridge)
    cycle = AlvaCycle(ultimate)
    thorn = ThornLedger(alva_bridge)
    ally_stability = AllyStability(alva_bridge, cycle)
    ally_survival = AllySurvival(alva_bridge, vitals)
    clock = PairClock(owner, keys, vitals, alva_bridge, ultimate, cycle, thorn)

    def validate_occupancy(ref, high, n):
        ref = _int(ref, 1, n-1, '고지대 점유 관측')
        if (occupancy is None or occupancy['occurrence'] != ref
                or not rows or rows[-1]['occurrence'] != ref
                or occupancy['generated_terrain_conflict']
                or type(high) is not bool or occupancy['high_ground_observed'] != high):
            raise ValueError('직전 고지대 점유와 피해 조건 일치 필요')
        return occupancy

    def imprint():
        return imprint_observations(module, allowed, dict(key_ids=[921034,92103401], events=imprint_events), rank, chain_variant=203401 in keys)

    def ice():
        return ice_observations(module, allowed, dict(key_ids=keys, events=ice_events), rank)

    def payload(e):
        p = e['receipt']
        if not isinstance(p, dict) or 'occurrence' in p:
            raise ValueError('단일 원장 번호 사용 필요')
        return dict(p, occurrence=e['occurrence'])

    for e in _events(state['events']):
        n, kind = e['occurrence'], e.get('event')
        common = ('event','occurrence')
        row = dict(event=kind, occurrence=n)
        alva = None
        ally_survival.check_attack(kind, e)
        targets.before_event(kind)
        thorn.before_event(kind)
        if stack and stack[-1] in ally_stability.hits and kind in ('alva_counter', AMBUSH_EVENT):
            raise ValueError('아군 안정 피해 이후 동일 적 행동의 공격 전 반격/매복 불가')
        supplied = STATE_FIELD in e
        after = e.get(STATE_FIELD)
        if supplied:
            e = {k: v for k, v in e.items() if k != STATE_FIELD}
        pro_damage = e.get('pro_damage_observation')
        if 'pro_damage_observation' in e:
            if pro_damage is None:
                raise ValueError('프로의 수단 실제 손실 객체 필요')
            e = {k: v for k, v in e.items() if k != 'pro_damage_observation'}
        validate_shield_key(e, cycle)
        key_projection = None
        if ATTACK_KEY in e:
            proof = e[ATTACK_KEY]
            e = {k:v for k,v in e.items() if k!=ATTACK_KEY}
            original = e.get('receipt')
            e, attack_stacks = project_attack(e, proof, cycle)
            key_projection = (original, attack_stacks, proof['base_attack']) if kind=='alva_counter' else (original, attack_stacks)
        if ALVA_SNAPSHOT in e:
            if kind not in ('chain_first_hit', 'chain_second_hit', AMBUSH_EVENT):
                raise ValueError('한파 또는 일반 매복의 앨바 지원 관측만 가능')
            # Optional provenance is independent of the legacy per-hit support schema.
            snapshot = e[ALVA_SNAPSHOT]
            leap = None
            if isinstance(snapshot,dict) and 'leap_defense' in snapshot:
                leap = snapshot['leap_defense']
                if not isinstance(leap,dict):
                    raise ValueError('도약키 방어 무시 관측 객체 필요')
                snapshot = {k:v for k,v in snapshot.items() if k!='leap_defense'}
                e = dict(e, **{ALVA_SNAPSHOT:snapshot})
            if isinstance(snapshot, dict) and 'thorn_source' in snapshot:
                source = snapshot['thorn_source']
                snapshot = {k: v for k, v in snapshot.items() if k != 'thorn_source'}
                e = dict(e, **{ALVA_SNAPSHOT: snapshot})
                alva = support_proof(e, owner)
                row['thorn_vulnerability'] = thorn.vulnerability(source, alva, targets)
            else:
                alva = support_proof(e, owner)
            if leap is not None:
                if 1065080827 in snapshot['already_applied_buff_ids']:
                    raise ValueError('도약키 방어 무시 중복 합산 불가')
                alva['leap_defense'] = leap_ally(leap, alva, cycle)
            alva_bridge.snapshot(alva, e[ALVA_SNAPSHOT]['shield_instances'])
            e = {k: v for k, v in e.items() if k != ALVA_SNAPSHOT}
        if ice_events and ice_events[-1]['event']=='slow_grant_observed' and not (kind=='ice' and isinstance(e.get('receipt'),dict) and e['receipt'].get('event')=='pro_slow_transition'):
            raise ValueError('응고 부여 직후 통합 상태 관측 필요')
        if pending_chain is not None and kind in ('turn_start', 'chain_first_hit', 'enemy_action_start', AMBUSH_EVENT):
            raise ValueError('대기 중인 한파 후속 타격 또는 생략 관측 필요')
        if kind == 'turn_start':
            _shape(e, common+('turn',))
            if stack:
                raise ValueError('미종료 적 행동이 있는 턴 변경 불가')
            turn = _int(e['turn'], turn+1, turn+1, '연속 턴')
            imprint_events.append(e)
            if vitals is not None:
                vitals.turn_start(e)
            last_attack_occurrence = None
            occupancy = None
        elif not turn:
            raise ValueError('턴 시작 관측 필요')
        elif kind == 'target_state':
            row['target_receipt'] = targets.observe(e)
            occupancy = None
        elif kind == 'ally_survival_sync':
            row['ally_survival'] = ally_survival.sync(e)
            occupancy = None
        elif kind in ALLY_STABILITY_EVENTS:
            if kind == 'ally_stability_damage' and stack:
                targets.alive(actions[stack[-1]]['enemy_id'])
            stable_event = {k: v for k, v in e.items() if k != 'survival'}
            row['ally_stability'] = ally_stability.apply(stable_event, stack, actions)
            survival = ally_survival.apply(e, row['ally_stability'])
            if survival is not None:
                row['ally_survival'] = survival
            occupancy = None
        elif kind in ALVA_CYCLE_EVENTS:
            if pending_chain is not None or (vitals is not None and vitals.pending_cast is not None):
                raise ValueError('미완료 한파 중 앨바 지수/스택 관측 미지원')
            row['alva_cycle'] = cycle.apply(e, turn, stack, rows, thorn)
            occupancy = None
        elif kind in ('alva_resource_state', 'alva_ultimate', 'alva_ultimate_multi', 'alva_echo', 'alva_direct_attack'):
            if stack or pending_chain is not None or (vitals is not None and vitals.pending_cast is not None):
                raise ValueError('미완료 행동 중 앨바 결전기/지수 관측 미지원')
            if kind == 'alva_resource_state':
                row['alva_resource'] = ultimate.resource(e)
            elif kind == 'alva_ultimate':
                row['ultimate'] = ultimate.cast(e, vitals)
            elif kind == 'alva_ultimate_multi':
                row['ultimate_multi'] = ultimate.multi_cast(e, vitals)
            elif kind == 'alva_echo':
                row['echo'] = ultimate.echo(e, tracked_stacks=cycle.stacks, stack_cap=cycle.cap)
                cycle.echo(row['echo'])
                thorn.spawn(row['echo'], turn)
            else:
                row['attack'] = ultimate.direct(e)
            if key_projection is not None:
                preserve_baseline(row[{'alva_echo':'echo','alva_ultimate':'ultimate','alva_direct_attack':'attack'}[kind]],
                                  *key_projection,echo=kind=='alva_echo')
            last_attack_occurrence = None
            occupancy = None
        elif kind in THORN_EVENTS:
            leap_break = 'leap_key_active_observed' in e
            if leap_break:
                if kind!='alva_thorn_break_attack' or 921065 not in cycle.keys or not _bool(e['leap_key_active_observed']):
                    raise ValueError('도약키 장착 및 파괴 공격 활성 관측 필요')
                e = {k:v for k,v in e.items() if k!='leap_key_active_observed'}
            row['thorn'] = thorn.apply(e, turn, targets, rows)
            if leap_break:
                hit = row['thorn']
                hit['leap_key_candidate'] = dict(key_id=921065,exact_displayed_base=str(Fraction(hit['exact_displayed_base'])*2),
                                                 runtime_binding_confirmed=False)
            occupancy = None
        elif kind in ALVA_EVENTS:
            if kind != 'alva_shield_state' and (pending_chain is not None or (vitals is not None and vitals.pending_cast is not None)):
                raise ValueError('한파 시전 중 별도 앨바 반격 이벤트 미지원')
            row.update(alva_bridge.apply(e, turn, stack, actions, rows, counter_key_projection=key_projection))
            occupancy = None
        elif kind in VITAL_EVENTS:
            if vitals is None:
                raise ValueError('보호막 및 지수 초기 관측 필요')
            if kind == 'shield_change' and e.get('reason') == 'enemy_damage':
                if (not rows or rows[-1]['event'] not in ('enemy_action_end', 'enemy_ice_end')
                        or rows[-1].get('action_id') != e.get('enemy_action_id')):
                    raise ValueError('직전 동일 적 행동 종료 후 보호막 소모 관측 필요')
            gain_hit = None
            if kind == 'kill_gain' and rows and rows[-1]['event'] in ('chain_first_hit','chain_second_hit','chain_second_skipped'):
                gain_hit = last_chain_hit
            if kind == 'pro_gain' and rows and rows[-1]['event']=='ice' and ice_events[-1]['event']=='pro_hit':
                gain_hit = ice_events[-1]
            row['vitals_receipt'] = vitals.apply(e, actions, stack, pending_chain, gain_hit=gain_hit)
            occupancy = None
        elif kind == 'imprint':
            _shape(e, common+('receipt',))
            p = payload(e)
            if p.get('event') == 'turn_start' or (p.get('event') == 'attack' and p.get('skill_id') in (AMBUSH_SKILL,103404014)):
                raise ValueError('턴 및 매복은 통합 이벤트로 입력 필요')
            if p.get('event')=='attack':
                if vitals is not None and (vitals.pending_cast is not None or p.get('skill_id') in (10340501,10340502,103405021,10340511,10340512,103405121)):
                    raise ValueError('한파는 통합 시전 및 타격 관측 필요')
                if pending_chain is not None:
                    raise ValueError('대기 중인 한파 후속 타격 필요')
                last_attack_occurrence = n
            if p.get('event') in ('summon_spawn','terrain_spawn') and p.get('attack_occurrence')!=last_attack_occurrence:
                raise ValueError('통합 원장 직전 공격 참조 필요')
            if p.get('event')=='summon_spawn':
                ref = _int(p.get('attack_occurrence'),1,n-1,'소환 원인 매복')
                source = next((h for h in hits if h['occurrence']==ref),None)
                if not source or not stack or source['enemy_action_id']!=stack[-1]:
                    raise ValueError('현재 적 행동의 명중 매복 소환 필요')
            if p.get('event')=='summon_pulse' and p.get('phase')=='spawn' and (not rows or rows[-1]['event']!='imprint' or rows[-1].get('receipt',{}).get('event')!='summon_spawn'):
                raise ValueError('통합 원장 소환 직후 생성 도발 필요')
            imprint_events.append(p)
            row['receipt'] = imprint()['observations'][-1]
            if p.get('event') == 'terrain_occupancy':
                occupancy = row['receipt']
            elif p.get('event') in ('terrain_spawn', 'terrain_remove', 'attack'):
                occupancy = None
        elif kind == 'ice':
            _shape(e, common+('receipt',))
            p = payload(e)
            if (pending_chain is not None or (vitals is not None and vitals.pending_cast is not None)) and p.get('event') == 'pro_hit':
                raise ValueError('대기 중인 한파 후속 타격 필요')
            if p.get('event') == 'target_action_end':
                raise ValueError('행동 종료 빙결은 동일 적 행동에 연결 필요')
            if p.get('event') == 'pro_hit':
                # Independent Pro damage receipt has no confirmed terrain/hit observation.
                # It must not reuse an earlier chain's terrain or occupancy evidence.
                last_attack_occurrence = None
                occupancy = None
                if vitals is not None:
                    if stack:
                        raise ValueError('열린 적 행동 중 프로의 수단 관측 미지원')
                    vitals.record_pro(p)
            ice_events.append(p)
            # Pro grant requires its next state transition. Validate full stream at end.
        elif kind in ('chain_first_hit', 'chain_second_hit'):
            if stack:
                raise ValueError('열린 적 행동 중 일반 한파 관측 미지원')
            first = pending_chain if kind == 'chain_second_hit' else None
            hit = chain_hit(e, rank, allowed, keys, hits, owner, turn, first, alva_proof=alva)
            row['occupancy_receipt'] = validate_occupancy(e['occupancy_occurrence'], hit['proof']['high_ground_observed'], n)
            occupancy = None
            ice_events.append(dict(event='passive_probe', occurrence=n, target_id=hit['target_id'], element='ice',
                                   selected_buff_id=e['direct_effects'].get('passive_target_buff_id')))
            imprint_events.append(dict(event='attack', occurrence=n, skill_id=hit['raw_skill_id'],
                                       target_id=hit['target_id'], hit_observed=hit['hit_observed']))
            last_attack_occurrence = n
            row['chain_hit'] = hit
            if vitals is not None:
                row['cast_occurrence'] = vitals.first_hit(hit) if kind == 'chain_first_hit' else first['cast_occurrence']
                hit['cast_occurrence'] = row['cast_occurrence']
            last_chain_hit = hit
            pending_chain = hit if kind == 'chain_first_hit' and hit['second_component_defined'] else None
        elif kind == 'chain_second_skipped':
            _shape(e, common+('first_hit', 'target_id', 'skip_observed'))
            if (pending_chain is None or _int(e['first_hit'], 1, n-1, '첫 타격') != pending_chain['occurrence']
                    or _int(e['target_id'], 1, 1000000, '대상') != pending_chain['target_id']
                    or pending_chain['target_hp_after'] != 0 or not _bool(e['skip_observed'])):
                raise ValueError('첫 타격 후 처치 대상의 명시적 후속 생략 필요')
            row.update(first_hit=e['first_hit'], target_id=e['target_id'], automatic_rule_confirmed=False)
            pending_chain = None
            occupancy = None
        elif kind == 'enemy_action_start':
            if vitals is not None and vitals.pending_cast is not None:
                raise ValueError('대기 중인 한파 첫 타격 필요')
            _shape(e, common+('action_id','enemy_id','attack_target_kind','attack_target_id',
                              'active_attack_observed','taunt_pulse_occurrence','parent_action_id')+ (('ally_hit_plan',) if 'ally_hit_plan' in e else ()))
            aid = _int(e['action_id'],1,1000000,'적 행동 ID')
            enemy = _int(e['enemy_id'],1,1000000,'적 ID')
            target = _int(e['attack_target_id'],1,1000000,'공격 대상')
            active = _bool(e['active_attack_observed'])
            parent = e['parent_action_id']
            if parent is not None:
                parent = _int(parent,1,1000000,'상위 적 행동')
            if aid in actions or parent != (stack[-1] if stack else None):
                raise ValueError('적 행동 중복 또는 상위 행동 불일치')
            if e['attack_target_kind'] not in ('summon','other'):
                raise ValueError('공격 대상 유형 필요')
            ref = e['taunt_pulse_occurrence']
            taunt = None
            if e['attack_target_kind']=='summon':
                current = imprint()
                summon = current['summons'].get(target)
                if not summon or not summon['active'] or summon.get('hp')==0:
                    raise ValueError('공격 대상의 활성 소환물 관측 필요')
            if ref is not None:
                ref = _int(ref,1,n-1,'도발 부여 관측')
                if e['attack_target_kind']!='summon':
                    raise ValueError('도발 공격의 소환물 대상 필요')
                pulse = next((r for r in current['observations'] if r['occurrence']==ref and r['event']=='summon_pulse'),None)
                receipt = next((r for r in current['taunts'] if r['summon_id']==target and r['target_id']==enemy),None)
                if (not pulse or pulse['summon_id']!=target or not receipt or not receipt['active_observed']
                        or receipt['last_grant_occurrence']!=ref):
                    raise ValueError('동일 적 및 소환물의 최신 활성 도발 관측 필요')
                taunt = dict(pulse_occurrence=ref, summon_id=target, buff_id=401012,
                             immediate_target_observed=enemy in pulse['immediate_targets'])
            if parent is not None:
                token = (ref,target,enemy)
                if (taunt is None or not taunt['immediate_target_observed'] or token in consumed_immediate
                        or ref <= actions[parent]['start_occurrence']):
                    raise ValueError('중첩 행동의 미사용 즉시 도발 관측 필요')
                consumed_immediate.add(token)
            actions[aid] = dict(enemy_id=enemy, turn=turn, start_occurrence=n, active_attack_observed=active,
                                attack_target_kind=e['attack_target_kind'], attack_target_id=target, taunt=taunt)
            if 'ally_hit_plan' in e:
                actions[aid]['ally_hit_plan'] = ally_stability.declare(e['ally_hit_plan'],target,e['attack_target_kind'])
            stack.append(aid)
            row.update(action_id=aid, **actions[aid])
        elif kind == AMBUSH_EVENT:
            # State-after and allied ice use the existing team ledger, not this partial bridge.
            if 'observed_state_after' in e or ALLY_ICE_FIELD in e:
                raise ValueError('제대 생존/앨바 상태는 별도 제대 원장 필요')
            aid = _int(e.get('enemy_action_id'),1,1000000,'적 행동 ID')
            action = actions.get(aid)
            if (not stack or stack[-1]!=aid or not action or not action['active_attack_observed']
                    or _int(e.get('unit_id'),1,1000000,'인형 ID')!=owner
                    or _int(e.get('target_id'),1,1000000,'대상 ID')!=action['enemy_id']):
                raise ValueError('현재 적 액티브 공격 및 동일 매복 대상 필요')
            if 'occupancy_occurrence' in e:
                proof = e.get(AMBUSH_EFFECT_FIELD)
                if not isinstance(proof, dict):
                    raise ValueError('매복 고지대 피해 조건 필요')
                row['occupancy_receipt'] = validate_occupancy(e['occupancy_occurrence'], proof.get('high_ground_observed', False), n)
                e = {k: v for k, v in e.items() if k != 'occupancy_occurrence'}
            occupancy = None
            if vitals is not None:
                if vitals.pending_cast is not None:
                    raise ValueError('대기 중인 한파 첫 타격 필요')
                row['vitals_receipt'] = vitals.ambush()
            hit = observed_ambush(e,rank,turn,hits,key_ids=keys)
            if alva is not None:
                if hit['element'] != 'ice' or 'damage_context' not in e:
                    raise ValueError('일반 빙결 매복 및 피해 조건 필요')
                supported = observed_ambush(e,rank,turn,hits,key_ids=keys,ally_ice_proof=alva)
                hit['alva_ally_ice_projection'] = supported['alva_ally_ice_projection']
            hits.append(hit)
            last_attack_occurrence = n
            if hit['skill_id']==AMBUSH_SKILL:
                # No hit/miss is inferred from an activation observation.
                proof = e.get(AMBUSH_EFFECT_FIELD,{})
                ice_events.append(dict(event='passive_probe',occurrence=n,target_id=action['enemy_id'],
                                       element='ice',selected_buff_id=proof.get('passive_target_buff_id')))
            row.update(ambush=hit, action_id=aid, taunt=action['taunt'])
        elif kind == 'ambush_hit_confirmed':
            _shape(e, common+('ambush_occurrence','hit_observed') + (('damage_observation',) if 'damage_observation' in e else ()))
            ref = _int(e['ambush_occurrence'],1,n-1,'매복 관측')
            if (not rows or rows[-1]['occurrence']!=ref or rows[-1]['event']!=AMBUSH_EVENT
                    or not hits or hits[-1]['occurrence']!=ref or hits[-1]['skill_id']!=AMBUSH_SKILL):
                raise ValueError('직전 일반 매복 명중 관측 필요')
            confirmed_hits[ref] = _bool(e['hit_observed'])
            if 'damage_observation' in e:
                if not confirmed_hits[ref]:
                    raise ValueError('명중 매복의 피해 관측 필요')
                ambush_damage[ref] = damage_observation(e['damage_observation'])
                row['damage_observation'] = ambush_damage[ref]
            imprint_events.append(dict(event='attack',occurrence=ref,skill_id=AMBUSH_SKILL,
                                       target_id=hits[-1]['target_id'],hit_observed=confirmed_hits[ref]))
            row.update(ambush_occurrence=ref,hit_observed=e['hit_observed'])
        elif kind == 'enemy_action_end':
            interrupted = e.get('outcome') == 'interrupted'
            _shape(e, common+('action_id','outcome') + (('interruption_observed',) if interrupted else ()))
            if interrupted and not _bool(e['interruption_observed']):
                raise ValueError('명시적 부분 중단 관측 필요')
            aid = _int(e['action_id'],1,1000000,'적 행동 ID')
            if not stack or stack[-1]!=aid or e['outcome'] not in ('executed','cancelled','interrupted'):
                raise ValueError('현재 적 행동 종료 및 관측 결과 필요')
            coverage = ally_stability.validate_end(aid,e['outcome'],actions[aid])
            stack.pop()
            actions[aid].update(end_occurrence=n,outcome=e['outcome'])
            row.update(action_id=aid,outcome=e['outcome'])
            if coverage is not None:
                row['ally_hit_resolution'] = coverage
                actions[aid]['ally_hit_resolution'] = coverage
        elif kind == 'enemy_ice_end':
            _shape(e, common+('action_id','buffs_after','isolated_observed'))
            aid = _int(e['action_id'],1,1000000,'적 행동 ID')
            action = actions.get(aid)
            if (not action or aid in ice_ended or not rows or rows[-1]['event']!='enemy_action_end'
                    or action.get('end_occurrence')!=rows[-1]['occurrence'] or action['outcome']!='executed'):
                raise ValueError('직전 실행 완료 적 행동의 단일 빙결 전환 관측 필요')
            ice_ended.add(aid)
            ice_events.append(dict(event='target_action_end',occurrence=n,target_id=action['enemy_id'],
                                   buffs_after=e['buffs_after'],isolated_observed=e['isolated_observed']))
            row['action_id']=aid
        else:
            raise ValueError('검토되지 않은 마키아토 통합 이벤트')
        targets.apply(e, row, after, supplied, actions, pro_damage)
        thorn.after_event(row)
        row['turn']=turn
        rows.append(row)
        clock.observe(n, turn)
    im, ic = imprint(), ice()
    ice_rows = {r['occurrence']:r for r in ic['observations']}
    for row in rows:
        ir = ice_rows.get(row['occurrence'])
        if row['event']==AMBUSH_EVENT:
            row['hit_observed'] = confirmed_hits.get(row['occurrence'])
        if ir is not None:
            row['ice_receipt'] = ir
            if row['event'] in (AMBUSH_EVENT, 'chain_first_hit', 'chain_second_hit') and ir['ambiguous_priority'] and ir['selected_condition_id'] is not None:
                raise ValueError('응고/결빙 동시 적용 피해 우선순위 미확정')
            if row['event'] in ('chain_first_hit', 'chain_second_hit'):
                chain = row['chain_hit']
                chain['ice_condition_complete'] = not (ir['condition_missing'] or ir['ambiguous_priority'])
                if not chain['ice_condition_complete']:
                    chain['nominal_damage_for_observed_critical'] = None
                    if 'alva_ally_ice_projection' in chain:
                        chain['alva_ally_ice_projection']['nominal_damage_for_observed_critical'] = None
            hit_row = row.get('chain_hit', row.get('ambush', {}))
            if row['event'] == AMBUSH_EVENT and row['occurrence'] in ambush_damage:
                damage = ambush_damage[row['occurrence']]
                hit_row['damage_observation'] = damage
                complete = not (ir['condition_missing'] or ir['ambiguous_priority'])
                hit_row['damage_comparison'] = compare_hit_damage(hit_row, damage, hit_row.get('research_damage')) if complete else None
                if 'alva_ally_ice_projection' in hit_row:
                    p = hit_row['alva_ally_ice_projection']
                    p['damage_comparison'] = dict(before=hit_row['damage_comparison'], after=compare_hit_damage(hit_row, damage, p['after'])) if complete else None
            if 'alva_ally_ice_projection' in hit_row:
                projection = hit_row['alva_ally_ice_projection']
                projection['ice_condition_complete'] = not (ir['condition_missing'] or ir['ambiguous_priority'])
                if 'chain_hit' in row and 'observed_damage_offered' in projection:
                    projection['damage_comparison'] = compare_chain_support(projection, hit_row)
    result = dict(observations=rows,actions=actions,open_action_ids=stack,imprint=im,ice=ic,
                pending_chain_first_hit=None if pending_chain is None else pending_chain['occurrence'],
                automatic_activation=False,damage_scoring=False,team_ledger_integrated=False)
    if alva_bridge.counters or alva_bridge.shield is not None or alva_bridge.own_shield is not None or ultimate.points is not None or alva_bridge.identity is not None:
        result['alva_bridge'] = dict(provider_id=alva_bridge.identity[0], provider_rank=alva_bridge.identity[1],
                                     counters=alva_bridge.counters, recipient_shield=alva_bridge.shield,
                                     automatic_activation=False, team_ledger_integrated=False)
        if alva_bridge.own_shield is not None:
            result['alva_bridge']['provider_shield'] = alva_bridge.own_shield
    if ultimate.points is not None:
        result['alva_bridge']['resource'] = ultimate.finish()
    if cycle.stacks is not None:
        result['alva_bridge']['cycle'] = cycle.finish()
    if thorn.summons:
        result['alva_bridge']['thorn_ledger'] = thorn.finish()
    if ally_stability.states:
        result['ally_stability_ledger'] = ally_stability.finish()
    if ally_survival.states:
        result['ally_survival_ledger'] = ally_survival.finish()
        result['ally_survival_ledger']['stability_by_recipient'] = {r: ally_stability.states[r] for r in ally_survival.states}
    if targets.states:
        result['target_ledger'] = targets.finish()
    if vitals is not None:
        result['vitals'] = vitals.finish()
    result['observed_context'] = clock.result(rows)
    return result
