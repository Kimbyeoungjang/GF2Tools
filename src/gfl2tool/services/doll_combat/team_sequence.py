"""Explicit cross-unit replay of reviewed support and extra-action receipts.

No automatic combat execution. The original mechanics remain the authority for
rank-bound caps and coefficients. Private damage overrides are produced here,
never accepted from caller JSON.
"""
from decimal import Decimal, localcontext
from .branch_copy import clone_checkpoint
from . import roster_springfield as sf

from ..combat_replay_limits import team_replay_scope
from .active_buffs import _TeamBuffCheckpoint, BUFF_EVENTS, validate_variant_buff_cast, BOUND_BUFF_EVENTS, bind_direct_grant, record_manual_cast_buff
from .buff_damage import MODEL, _compare_team_buff_damage, _select_component
from .mechanics import resolve_doll_mechanics, _advance_dedicated_receipts
from .mechty_buffs import RULES as MECHTY_BUFF_RULES
from .mechty_grenade import configure_roster_grenades
from .mechty_grenade_formula import COEFFICIENT
from .profile import _rank_catalog
from .skill_sources import direct_skill_category
from .sentinel_lainie import observed_compound_component, NAMED_RECORD_RESET
from .sentinel_makiatto import SKILL_CRITICAL_CHAINS, AMBUSH_EVENT, AMBUSH_EFFECT_FIELD, observed_ambush, DIRECT_EFFECT_FIELD, direct_effects, compare_chain_stack
from .support_vector import FIXED_SPLASH
from .sentinel_klukai import SKILL_RECAST_ELIGIBILITY
from .support_alva import (COUNTER_EVENT, observed_counter, compare_counter_stability,
                           ALLY_ICE_FIELD, observed_ally_ice_effects, compare_ally_ice_observation, ally_ice_overlap_ids)
from .vanguard_daiyan import displayed_stack_bonus_permille
from .tololo_cooldowns import start_cooldowns, tick_cooldowns, advance_cooldowns
from .receipts import _bool, _events, _int, _shape
from .observed_followups import ObservedFollowups, TYPED_EVENT, CHILD_ATTACK_EVENT, COMMAND_ATTACK_EVENT
from .extra_slot_attacks import EXTRA_ATTACK_EVENT
from .extra_slot_effects import EXTRA_EFFECT_EVENT, ExtraSlotEffects
from .buff_chains import CHAIN_EVENTS, EFFECT_EVENT, validate_chain_event
from .chain_actions import ChainActions
from .status_callbacks import STATUS_FORECAST_EVENT
from .observed_attack_damage import observed_damage_summary, predicted_status_damage_summary
from .callback_effects import resolve_callback_effects
from .followup_state import apply_followup_state, FIELD as FOLLOWUP_STATE_FIELD
from .team_summons import SUMMON_EVENTS, TeamSummons
from .team_mirages import EVENT as MIRAGE_EVENT, TeamMirages
from .team_survival import SURVIVAL_EVENTS, TeamSurvival
from .team_enemy import ENEMY_EVENTS, TeamEnemy
from .team_stability import STATE_EVENTS, TeamStability
from .team_resources import RESOURCE_EVENTS, TeamResources
from .team_readiness import review_team_actions
from .team_keys import KEY_EVENTS, TeamKeys
from .buff_active_data import reviewed_debuff_evidence
from .team_action_effects import OPTIONAL_HITS, bind_hit_observation
from .peritya_support import ROSTER_SUPPORT_EVENT, nominal_support_gain, nominal_support_skill
from .acid_schedule_nominal import AREA
from .acid_element_context import ACID_SKILLS, PHYSICAL_SKILLS
from .klukai_resources import nominal_resource_step
from .acid_matrix_target_modifiers import configure_roster_acid, strong_acid_reduction_permille
from .team_equipment import EQUIPMENT_EVENTS, TeamEquipment
from .team_remolding import REMOLDING_EVENTS, TeamRemolding
from .team_phenomena import PHENOMENON_EVENTS, TeamPhenomena
from ..combat_formula_research import _number

SEQUENCE_MODEL = 'assume_additive_confirmed_sequence'
HIT_FIELDS = ('attacker_id', 'target_id', 'selection', 'component_index', 'element',
              'attack_type', 'panel', 'target_base_defense', 'weakness_count',
              'cover_multiplier', 'other_effects')


def validate_hit_shape(hit):
    from .reference_scalars import REFERENCE_BASIS_FIELD
    _shape(hit, HIT_FIELDS + ((REFERENCE_BASIS_FIELD,) if isinstance(hit, dict) and REFERENCE_BASIS_FIELD in hit else ()))


@team_replay_scope()
def replay_team_sequence(*, revision, members, model, tololo_initial, events, formula_observations=None, record_observations=None, _observed_context=False):
    return _replay_team_sequence(revision=revision, members=members, model=model, tololo_initial=tololo_initial,
        events=events, formula_observations=formula_observations, record_observations=record_observations,
        _observed_context=_observed_context)


@team_replay_scope()
def _replay_search_branch(*, revision, members, model, tololo_initial, events, _branch=None, _capture=None):
    """Private search-only branch. Whole-stream validation remains mandatory."""
    list(_events(events))
    if any(e.get('event') == MIRAGE_EVENT for e in events):
        return replay_team_sequence(revision=revision, members=members, model=model,
                                    tololo_initial=tololo_initial, events=events)
    return _replay_team_sequence(revision=revision, members=members, model=model,
        tololo_initial=tololo_initial, events=events, _branch=_branch, _capture=_capture)


def _replay_team_sequence(*, revision, members, model, tololo_initial, events, formula_observations=None,
                          record_observations=None, _observed_context=False, external_water=None,
                          _branch=None, _capture=None):
    # Private bridge: only the validated shared Springfield clock supplies these receipts.
    external_water = {} if external_water is None else external_water

    if model != SEQUENCE_MODEL:
        raise ValueError('확인된 순서의 부분 합연산 연구 가정 필요')
    # Reuse the roster and revision checks, even for empty buff streams.
    buff_checkpoint = _TeamBuffCheckpoint(revision, members, 'assume_additive')
    initial_buff_replay = buff_checkpoint.advance([])
    roster = {m['unit_id']: m for m in members}
    survival = TeamSurvival(revision, roster)
    enemy = TeamEnemy(roster)
    mirages = TeamMirages(revision, roster, events)
    summons = TeamSummons(revision, roster)
    stability = TeamStability(revision, roster)
    resources = TeamResources(revision, roster)
    keys = TeamKeys(revision, roster)
    equipment = TeamEquipment(revision, roster)
    dynamic_remolding = TeamRemolding(revision, equipment)
    phenomena = TeamPhenomena(revision, roster)
    q = {u: [] for u, m in roster.items() if m['doll_id'] == 1027}
    t = {u: [] for u, m in roster.items() if m['doll_id'] == 1025}
    if not isinstance(tololo_initial, list) or len(tololo_initial) != len(t):
        raise ValueError('모든 토로로의 초기 지수와 스택 필요')
    initial = {}
    for row in tololo_initial:
        _shape(row, ('unit_id', 'initial_points', 'initial_stacks') + (('cooldown_plan',) if 'cooldown_plan' in row else ()))
        u = _int(row['unit_id'], 1, 1000000, '토로로 ID')
        if u not in t or u in initial:
            raise ValueError('토로로 초기 상태 대상 불일치 또는 중복')
        initial[u] = dict(initial_points=_int(row['initial_points'], 0, 6, '기본 지수'),
                          initial_stacks=_int(row['initial_stacks'], 0, 8, '스택'))

    def mechanic(u, kind, stream, previous=None):
        m = roster[u]
        state = dict(events=stream if previous is None else stream[len(previous['events']):])
        if kind == 'potential_replay':
            state.update(initial[u])
        if previous is not None:
            return _advance_dedicated_receipts(revision=revision, doll_id=m['doll_id'], rank=m['rank'],
                                               mechanic=kind, state=state, previous=previous)
        return resolve_doll_mechanics(revision=revision, doll_id=m['doll_id'], rank=m['rank'],
                                      mechanic=kind, state=state)['result']

    q_state = {u: mechanic(u, 'support_replay', stream) for u, stream in q.items()}
    t_state = {u: mechanic(u, 'potential_replay', stream) for u, stream in t.items()}
    for row in tololo_initial:
        if 'cooldown_plan' in row:
            u = row['unit_id']
            start_cooldowns(t_state[u],row['cooldown_plan'],roster[u]['rank'])
    from .team_observed_context import ResourceClock
    resource_clock = ResourceClock(resources.states,t_state,q_state) if _observed_context else None
    grades, _ = _rank_catalog()
    maki_pending = {}
    klukai_casts = {}
    klukai_counter = {}
    klukai_counter_sources = set()
    klukai_counter_events = []
    acid_states, acid_events, acid_hit_snapshots = {}, [], {}
    acid_ticks = []
    toxic_events = []
    toxic_bursts, toxic_cast_ids = [], set()
    acid_action = None
    springfield_info = {}
    talis = {}
    overflow = {}
    drift_primary_casts = {}
    roster_recast_sources = {}
    vector_fixed = []
    unmodeled_lainie_hits = []
    unmodeled_persona_hits = []
    daiyan_streams, daiyan_states = {}, {}
    open_action = set()
    used_support = set()
    guardian_cast_turns = {}
    sleepwalking = {}
    sleepwalking_events = []
    sleepwalking_hit_bonuses = {}
    rank6_passive_source = None
    rank6_passive_hits = {}
    grenade_events = []
    grenade_pending = {}
    sleepwalking_night_pending = {}
    grenade_support_sources = {}
    grenade_support_cursor = {}
    grenade_support_window = None
    peritya_state = {u: dict(used=0, limit=10 if m['rank']==6 else 6) for u,m in roster.items() if m['doll_id']==1021}
    used_water = set()
    skipped_optional_hits, optional_observations = {}, set()
    support_variants, variant_observations = {}, set()
    buffs, hits, hit_ids, resolved, trace = [], [], {}, {}, []
    turn = 0
    latest_buff = 0
    direct_grants = set()
    manual_cast_buffs = set()
    extra_effects = ExtraSlotEffects(roster)
    chain_actions = ChainActions(roster)
    # The private buff stream is append-only. Reuse only the current validated
    # prefix; a new event always invalidates it, including no-op chain effects.
    buff_replay_length = 0
    current_buff_replay = initial_buff_replay

    def validated_buff_replay():
        nonlocal buff_replay_length, current_buff_replay
        if len(buffs) != buff_replay_length:
            current_buff_replay = buff_checkpoint.advance(buffs[buff_replay_length:])
            buff_replay_length = len(buffs)
        return current_buff_replay
    action_reviews = []
    ally_ice_proofs = {}
    makiatto_direct_proofs = {}

    def callback_effect_resolver(event):
        unit, target = event['unit_id'], event['target_id']
        options = event['active_buff_context']
        origin = hit_snapshot(unit,target)
        origin['hit'] = dict(attacker_id=unit,target_id=target,element=options['element'],
                             attack_type=options['attack_type'],weakness_count=event['damage_context']['weakness_count'])
        return resolve_callback_effects(event,origin,equipment,keys)

    callbacks = ObservedFollowups(revision, roster, callback_effect_resolver)

    def hit_snapshot(u, target):
        ally = survival.allies.get(u)
        exact_hp = {}
        if ally is not None and ally['max_hp'] > 0:
            from fractions import Fraction
            ratio = Fraction(ally['hp']) * 1000 / Fraction(ally['max_hp'])
            if ratio.denominator == 1:
                exact_hp['hp_permille'] = int(ratio)
        exact_hp.update(enemy.exact_hp_snapshot(target))
        # A previous hit may have changed the gauge/HP even when the expected
        # damage is known. Never infer the post-hit state from that damage.
        fresh_stability = {uid: row for uid, row in stability.states.items()
                           if max(enemy.last_attack.get(uid, 0), enemy.last_source_attack.get(uid, 0)) <= stability.last_observation[uid]}
        target_gauge = fresh_stability.get(target)
        own_gauge = fresh_stability.get(u)
        target_hp = enemy.states.get(target) if enemy.last_attack.get(target, 0) <= enemy.last_observation.get(target, -1) else None
        key_state = {}
        if target_gauge is not None:
            key_state.update(target_stability=target_gauge['current'], target_broken=target_gauge['broken'])
        if own_gauge is not None:
            key_state['self_stability'] = own_gauge['current']
        if target_hp is not None:
            key_state.update(target_hp_not_full=target_hp['hp'] < target_hp['max_hp'],
                             target_hp=target_hp['hp'], target_shield=target_hp['shield'])
        if ally is not None:
            key_state.update(self_hp=ally['hp'], self_max_hp=ally['max_hp'], self_shield=ally['shield'])
        # A positive observation comes from the validated, path-local buff
        # replay. Absence in this partial ledger cannot establish False.
        debuffs = {}
        if latest_buff and (u in keys.loadouts or u in equipment.loadouts or u in phenomena.loadouts):
            row = buff_snapshot().get(target, {})
            debuffs = reviewed_debuff_evidence(row.get('active_buffs', ()), latest_buff)
            if 'target_defense_debuff' in debuffs:
                key_state['target_defense_debuff'] = True
                key_state['target_defense_debuff_evidence'] = debuffs['target_defense_debuff']
        if 'hp_permille' in exact_hp:
            key_state['hp_permille'] = exact_hp['hp_permille']
        return dict(key_predicate_snapshot=key_state, reviewed_debuff_evidence=debuffs, phenomenon_snapshot=phenomena.snapshot(u, target, survival.allies, fresh_stability,
                                                        exact_hp=exact_hp),
                    ally_key_candidates=keys.ally_candidates(u, survival.allies),
                    equipment_state_snapshot=equipment.snapshot(u), exact_hp_observation=exact_hp,
                    equipment_aura_candidates=equipment.aura_candidates(u, survival.allies),
                    equipment_observations={**({'shielded': ally['shield'] > 0} if ally is not None else {}),
                        **({'target_stability_broken': target_gauge['broken']} if target_gauge is not None else {})})

    def capture_ally_ice(e, u):
        if ALLY_ICE_FIELD not in e:
            return
        h = e['hit']
        target = _int(h['target_id'], 1, 1000000, '빙결 타격 대상')
        if target not in enemy.states or enemy.last_attack.get(target, 0) > enemy.last_observation[target]:
            raise ValueError('앨바 아군 효과의 최신 적 상태 관측 필요')
        ally_ice_proofs[len(hits)] = observed_ally_ice_effects(e[ALLY_ICE_FIELD], h, roster,
            survival.allies, survival.shield_instances.units.get(u))

    def capture_makiatto_direct(e, u):
        if DIRECT_EFFECT_FIELD not in e:
            return
        h = e['hit']
        if u not in roster or roster[u]['doll_id'] != 1034:
            raise ValueError('마키아토 직접 효과 소유자 불일치')
        target = _int(h['target_id'], 1, 1000000, '직접 타격 대상')
        if target not in enemy.states or enemy.last_attack.get(target, 0) > enemy.last_observation[target]:
            raise ValueError('마키아토 직접 효과의 최신 적 상태 관측 필요')
        makiatto_direct_proofs[len(hits)] = direct_effects(e[DIRECT_EFFECT_FIELD], roster[u]['rank'], h,
            keys.loadouts.get(u, {}).get('key_ids', ()), callbacks.receipts, e['occurrence'], turn)

    def advance_klukai_counter(unit, n, cause, gain):
        state = klukai_counter[unit]
        sid = state['ultimate_skill_id']
        before = next(c['remaining'] for c in resources.states[unit]['cooldowns'] if c['skill_id']==sid)
        counter = state['counter']
        remaining, after, thresholds = nominal_resource_step(counter, before, gain, roster[unit]['rank'])
        if after != before:
            resources.apply(dict(event='team_resource_event', occurrence=n, unit_id=unit,
                receipt=dict(event='confirmed_cooldown_set', skill_id=sid, remaining=after)),
                turn, hit_ids, survival, stability, enemy, buffs)
        state['counter'] = remaining
        klukai_counter_events.append(dict(unit_id=unit, occurrence=n, turn=turn, cause=cause, gain=gain,
            counter_before=counter, counter_after=remaining, cooldown_before=before, cooldown_after=after,
            thresholds=thresholds, extra_acid_grant_candidate=roster[unit]['rank']>=2 and thresholds>0))

    def finish_acid_action(unit, n, causes):
        state = acid_states[unit]
        old = state['stacks']
        def grant(gain, cause):
            before = state['stacks']
            state['stacks'] = min(15, before+gain)
            if 'duration' in state:
                state['duration'] = 2
            acid_events.append(dict(unit_id=unit, occurrence=n, turn=turn, cause=cause,
                stacks_before=before, stacks_after=state['stacks'], nominal_gain=gain))
        for event in causes:
            cause = event['cause']
            if cause == 'own_active_damage':
                grant(2 if state['stacks'] else 1,cause)
            elif cause in ('ally_acid_damage','ally_acid_support_damage','ally_acid_grenade_damage') and state['stacks']:
                grant(2,cause)
        if state['stacks']:
            for event in causes:
                for _ in range(event['thresholds']):
                    grant(1,'resource_threshold')
        return old, state['stacks']

    def count_klukai_hit(h, n, kind):
        attacker = h['attacker_id']
        sid = h['selection']['skill_id']
        for unit, state in klukai_counter.items():
            if h['target_id'] != state['target_id']:
                raise ValueError('클루카이 명목 누적 연구는 동일 단일 적만 지원')
            if unit in survival.allies and survival.allies[unit]['hp']==0:
                continue
            if kind in ('confirmed_hit','klukai_drift_primary'):
                cast_id = resources.latest_cast.get(attacker)
                cast = resources.casts.get(cast_id)
                if not cast or cast['turn']!=turn or cast['unit_id']!=attacker:
                    continue
                parent = cast['skill_id']
                if kind=='confirmed_hit' and parent!=sid:
                    continue
                if kind=='klukai_drift_primary' and SKILL_RECAST_ELIGIBILITY.get(parent,(None,))[0]!=sid:
                    continue
                cause = ('own_active_damage' if attacker==unit and parent in ACID_SKILLS and parent!=10520101
                    else 'ally_acid_damage' if attacker!=unit and (parent in ACID_SKILLS or (roster[attacker]['doll_id']==1051 and parent==10510101 and h['selection'].get('mechty_dream_variant_id')==10510102)) and h['element']=='acid' else None)
                source = (unit, cast_id, cause)
                if cause and source not in klukai_counter_sources:
                    klukai_counter_sources.add(source)
                    advance_klukai_counter(unit,n,cause,1)
                    acid = acid_states.get(unit,{})
                    if (cause=='own_active_damage' and kind=='klukai_drift_primary' and
                            parent in (10520402,10520403) and 'toxic_duration' in acid):
                        if acid_action is None or acid_action['unit_id']!=unit:
                            raise ValueError('독성 결전기 행동 시작 필요')
                        before = acid['toxic_duration']
                        acid['toxic_duration'] = 2
                        toxic_events.append(dict(unit_id=unit,target_id=state['target_id'],occurrence=n,turn=turn,
                            cause='drift_primary',buff_id=340703 if roster[unit]['rank']>=5 else 340702,
                            duration_before=before,duration_after=2,actual_application_confirmed=False))
            elif attacker!=unit and kind in (ROSTER_SUPPORT_EVENT,'qiongjiu_support','qiongjiu_support_if_available'):
                if sid in ACID_SKILLS and h['element']=='acid':
                    advance_klukai_counter(unit,n,'ally_acid_support_damage',1)
                if 205204 in resources.initial[unit]['key_ids']:
                    advance_klukai_counter(unit,n,'ally_support_key',1)

    def rank6_passive_damage(h, kind):
        # The passive's area support value replaces its ordinary area value.
        # Normal Peritya support is explicitly single in this research model.
        if rank6_passive_source is None:
            return h, None
        if rank6_passive_source in survival.allies and not survival.allies[rank6_passive_source]['hp']:
            raise ValueError('6돌 패시브 제공자 생존 가설 필요')
        acid = 25 if h['element']=='acid' else 0
        area = (80 if kind==ROSTER_SUPPORT_EVENT else 20) if h['attack_type']=='area' else 0
        basic = (kind=='confirmed_hit' and h['attacker_id']==rank6_passive_source
                 and h['selection']['skill_id']==10510101 and h['attack_type']=='single')
        bonus, crit = 50 if basic else 0, 80 if basic else 0
        effects = dict(h['other_effects'])
        with localcontext() as ctx:
            ctx.prec = 256
            effects['damage_bonus_percent'] = str(_number(effects['damage_bonus_percent'],'6돌 제외 피해')+acid+area+bonus)
            effects['crit_damage_bonus_pp'] = str(_number(effects['crit_damage_bonus_pp'],'6돌 제외 치명 피해')+crit)
        return dict(h,other_effects=effects), dict(source_unit_id=rank6_passive_source,
            acid_bonus_percent=acid,area_bonus_percent=area,basic_bonus_percent=bonus,
            basic_crit_damage_bonus_pp=crit,actual_application_confirmed=False)

    def append_hit(h, n, kind, receipt=None):
        validate_hit_shape(h)
        u = _int(h['attacker_id'], 1, 1000000, '공격자')
        target = _int(h['target_id'], 1, 1000000, '피격자')
        if u not in roster or target in roster or target in summons.instances:
            raise ValueError('제대 공격자 및 외부 적 대상 필요')
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        if u in survival.allies and survival.allies[u]['hp'] == 0:
            raise ValueError('관측된 사망 인형의 후속 공격 미지원')
        snapshot = hit_snapshot(u, target)
        selection = h['selection']
        if 'mechty_dream_variant_id' in selection and (kind!='confirmed_hit' or roster[u]['doll_id']!=1051 or h['element']!='acid' or h['attack_type']!='single'):
            raise ValueError('미슈티 꿈 일반공격은 단일 산성 직접 타격 필요')
        # Classify only a current-rank direct hit, including an explicitly
        # observed field10 replacement. Never inherit the resource slot's
        # category or assign a parent category to a callback/child hit.
        if kind == 'confirmed_hit':
            category = direct_skill_category(roster[u]['doll_id'], roster[u]['rank'], selection)
            if category is not None:
                snapshot['source_skill_category'] = category
        enemy.register_hit(n, turn, target, u, kind)
        resources.validate_hit(u, h['selection'], turn)
        if receipt is not None:
            if _number(h['other_effects'].get('fixed_damage') if isinstance(h['other_effects'], dict) else None, '고정 피해') != 0:
                raise ValueError('고유 타격 경로의 기타 고정 피해 미지원')
            resolved[len(hits)] = receipt
        priced = dict(h, after_occurrence=latest_buff)
        if any('grenades' in r for r in sleepwalking.values()) and (enemy.states or any(prior['hit']['target_id']!=target for prior in hit_ids.values())):
            raise ValueError('몽유 유탄은 전체 전투에서 동일한 생존 단일 적 필요')
        if sleepwalking:
            source, active = next(iter(sleepwalking.items()))
            if active['turn'] != turn:
                raise ValueError('몽유 턴 시작 갱신 필요')
            sid = selection.get('mechty_dream_variant_id',selection['skill_id'])
            if (sid in ACID_SKILLS and h['element']!='acid') or (sid in PHYSICAL_SKILLS and h['element']!='physical'):
                raise ValueError('몽유 연구의 확인된 타격 속성과 원본 불일치')
            excitement = active['acid_bonus_percent'] if h['element']=='acid' else 0
            sweet_sleep = active['sweet_sleep_bonus_percent'] if u==source else 0
            if excitement or sweet_sleep:
                effects = dict(h['other_effects'])
                with localcontext() as ctx:
                    ctx.prec=256
                    effects['damage_bonus_percent'] = str(_number(effects['damage_bonus_percent'],'기타 피해')+excitement+sweet_sleep)
                priced['other_effects'] = effects
                sleepwalking_hit_bonuses[n] = dict(source_unit_id=source,acid_bonus_percent=excitement,
                    sweet_sleep_bonus_percent=sweet_sleep,actual_application_confirmed=False)
        if acid_states:
            if acid_action is None:
                raise ValueError('강산 연구 타격의 행동 시작 필요')
            unit = next(iter(acid_states))
            state = acid_states[unit]
            if target != klukai_counter[unit]['target_id']:
                raise ValueError('강산 연구 동일 단일 적 필요')
            if 'toxic_duration' in state and unit in survival.allies and not survival.allies[unit]['hp']:
                raise ValueError('독성 수명 연구 부여자 생존 필요')
            stacks = acid_action['stacks']
            reduction = strong_acid_reduction_permille(stacks,roster[unit]['rank'],state['defense_mode'])
            defense = _number(h['target_base_defense'],'강산 제외 방어력')
            with localcontext() as ctx:
                ctx.prec = 256
                effective = defense*(1-Decimal(reduction)/1000)
            priced['target_base_defense'] = effective
            acid_hit_snapshots[n] = dict(stacks=stacks, base_defense=defense, effective_defense=effective,
                reduction_permille=reduction, defense_mode=state['defense_mode'], actual_application_confirmed=False)
        if acid_states and 'global_research' in state and u==unit and kind=='confirmed_hit' and selection['skill_id']==10520403:
            raise ValueError('6돌 전역 연구에는 결전기 최초/재시전 경로 필요')
        # Explicit single-target toxic cast research. No inferred death, spread,
        # support or extra counter for the forced burst; optional panel projection.
        if acid_states and ('toxic_cast_forced_damage' in state or 'toxic_cast_panel_formula' in state) and u==unit and kind=='confirmed_hit' and selection['skill_id'] in (10520701,10520702,10520703):
            rank = roster[u]['rank']
            sid = selection['skill_id']
            if any(b.get('buff_id') in (340700,340701,340702,340703,105207033) for b in buffs):
                raise ValueError('독성 시전의 수동 독성/조건부 피해 버프 중복 금지')
            cast_id = resources.latest_cast.get(u)
            cast = resources.casts.get(cast_id)
            if (sid != (10520703 if rank>=5 else 10520702) or h['element']!='acid' or h['attack_type']!='area'
                    or acid_action['unit_id']!=u or not cast or cast['turn']!=turn or cast['skill_id']!=sid
                    or cast_id in toxic_cast_ids or receipt is not None or h['component_index']!=0):
                raise ValueError('독성 시전은 현재 돌파의 단일 범위 산성 직접 타격 필요')
            toxic_cast_ids.add(cast_id)
            before = state['toxic_duration']
            pregrant = rank>=5 and bool(stacks or before)
            bonus = 30 if before or pregrant else 0
            # Raw direct coefficient independently audited; do not apply a
            # displayed conditional percentage as an unconditional skill term.
            resolved[len(hits)] = special(h,u,sid,1100 if rank>=5 else 900,bonus,
                'nominal_toxic_cast',dict(source_skill_id=sid,existing_toxic=bool(before),pregrant=pregrant,
                    nominal_damage_bonus_percent=bonus,actual_application_confirmed=False),{},attack_type='area')
            state['toxic_duration'] = 2
            toxic_events.append(dict(unit_id=u,target_id=target,occurrence=n,turn=turn,cause='toxic_cast',
                buff_id=340703 if rank>=5 else 340702,duration_before=before,duration_after=2,
                pregrant=pregrant,damage_bonus_percent=bonus,actual_application_confirmed=False))
            burst = dict(unit_id=u,target_id=target,occurrence=n,turn=turn,cast_occurrence=cast_id,
                         skill_id=sid,actual_application_confirmed=False)
            config = (dict(panel_formula=state['toxic_cast_panel_formula']) if 'toxic_cast_panel_formula' in state
                      else dict(forced_damage=state['toxic_cast_forced_damage']))
            price_toxic_burst(burst,config,priced,u,target,rank)
            toxic_bursts.append(burst)
        if talis and (target!=talis['target'] or enemy.states or stability.states or survival.allies):
            raise ValueError('타리스 연구의 고정 적 및 정적 체력 가설 불일치')
        if springfield_info:
            if target != springfield_info['target_id'] or target in stability.states or target in enemy.states:
                raise ValueError('거짓 정보 연구는 안정/체력 관측 없는 동일 생존 적 필요')
            priced, projection = sf.project(springfield_info,priced,turn)
            if projection is not None:
                snapshot['springfield_false_info_projection'] = projection
        if talis:
            priced, projection = sf.talis_water_project(talis, priced, turn, roster[talis['source']]['rank'], kind)
            if projection is not None:
                snapshot['springfield_talis_water_projection'] = projection
        if overflow:
            if target!=overflow['target'] or enemy.states or stability.states or survival.allies:
                raise ValueError('넘치는 보살핌 고정 적/부분 체력 원장 가설 불일치')
            priced, projection = sf.overflow_project(overflow, priced, turn, kind)
            if projection is not None:
                snapshot['springfield_overflow_projection'] = projection
        priced, passive = rank6_passive_damage(priced,kind)
        if passive is not None:
            rank6_passive_hits[n] = passive
        hits.append(priced)
        hit_ids[n] = dict(hit=h, kind=kind, turn=turn, index=len(hits)-1, **snapshot)
        if klukai_counter:
            count_klukai_hit(h,n,kind)

    def price_toxic_burst(burst, config, priced, u, target, rank):
        if 'panel_formula' in config:
            spec = config['panel_formula']
            coefficient = 800 if rank>=5 else 600
            burst_sid = 340703 if rank>=5 else 340702
            effects = dict(spec['other_effects'])
            # Reuse only the reviewed cast panel and start-defense operand.
            # The parent's +30% toxic conditional is not a burst modifier.
            if sleepwalking:
                active = next(iter(sleepwalking.values()))
                with localcontext() as ctx:
                    ctx.prec = 256
                    effects['damage_bonus_percent'] = _number(effects['damage_bonus_percent'],'폭발 피해') + active['acid_bonus_percent']
            auxiliary = dict(attacker_id=u,target_id=target,selection=dict(rank=rank,skill_id=burst_sid),
                component_index=0,element='acid',attack_type='area',panel=priced['panel'],
                target_base_defense=priced['target_base_defense'],weakness_count=spec['weakness_count'],
                cover_multiplier=spec['cover_multiplier'],other_effects=effects)
            receipt_burst = special(auxiliary,u,burst_sid,coefficient,0,'nominal_toxic_burst_panel_formula',
                'RC320_reviewed_literal_candidate',{},attack_type='area')
            auxiliary, passive = rank6_passive_damage(auxiliary,'nominal_toxic_burst')
            if passive is not None:
                burst['nominal_mechty_rank6_passive'] = passive
            projection = _compare_team_buff_damage(revision=revision,members=members,model=MODEL,events=buffs,
                hits=[dict(auxiliary,after_occurrence=priced['after_occurrence'])],resolved={0:receipt_burst},
                _validated_buff_replay=validated_buff_replay())['hits'][0]
            burst.update(assumed_damage=projection['after']['expected_damage'],before_damage=projection['before']['expected_damage'],
                formula=projection,damage_mode='panel_formula',coefficient_permille=coefficient,burst_skill_id=burst_sid,
                defense_snapshot='action_start',buff_snapshot='cast',panel=dict(priced['panel']))
        else:
            burst['assumed_damage'] = config['forced_damage']
        return burst

    def special(h, u, sid, raw, bonus, mode, provenance, effects, attack_type="single"):
        validate_hit_shape(h)
        _shape(h['selection'], ('rank', 'skill_id'))
        if (type(h['attacker_id']) is not int or h['attacker_id'] != u or
                type(h['selection']['rank']) is not int or h['selection']['rank'] != roster[u]['rank'] or
                type(h['selection']['skill_id']) is not int or h['selection']['skill_id'] != sid or
                type(h['component_index']) is not int or h['component_index'] != 0 or h['attack_type'] != attack_type):
            raise ValueError('고유 타격의 공격자·돌파·스킬·피해 구성 불일치')
        return dict(selection=dict(mode=mode, components=[Decimal(raw)/1000],
                                   damage_bonus_percent=Decimal(bonus), source=None),
                    effects=effects, provenance=provenance)

    def buff_snapshot():
        return {r['recipient_id']:r for r in validated_buff_replay()['recipients']}

    def callback_snapshot(event):
        return buff_snapshot() if 'active_buff_context' in event else None

    def rank_skill(u, sid):
        if type(sid) is not int or sid not in {r['skill_id'] for r in grades[roster[u]['doll_id'], roster[u]['rank']]}:
            raise ValueError('현재 돌파 참조 스킬 필요')
        return sid

    def special_unit(e, doll):
        u = _int(e.get('unit_id'), 1, 1000000, '고유 인형 ID')
        if not turn or u not in roster or roster[u]['doll_id'] != doll:
            raise ValueError('확인된 턴 및 고유 인형 대상 필요')
        return u

    start = 0
    if _branch is not None:
        start, saved = _branch
        fresh_source, fresh_variant = buff_checkpoint.source, buff_checkpoint.variant
        (
            buff_checkpoint, roster, survival, enemy, mirages, summons, stability, resources, keys, equipment,
            dynamic_remolding, phenomena, q, t, initial, q_state, t_state, resource_clock, maki_pending,
            klukai_casts, klukai_counter, klukai_counter_sources, klukai_counter_events, acid_states, acid_events,
            acid_hit_snapshots, acid_ticks, toxic_events, toxic_bursts, toxic_cast_ids, acid_action, springfield_info, talis, overflow,
            drift_primary_casts, roster_recast_sources, vector_fixed, unmodeled_lainie_hits,
            unmodeled_persona_hits, daiyan_streams, daiyan_states, open_action, used_support, guardian_cast_turns,
            sleepwalking, sleepwalking_events, sleepwalking_hit_bonuses, rank6_passive_source, rank6_passive_hits,
            grenade_events, grenade_pending, sleepwalking_night_pending, grenade_support_sources,
            grenade_support_cursor, grenade_support_window, peritya_state, used_water, skipped_optional_hits,
            optional_observations, support_variants, variant_observations, buffs, hits, hit_ids, resolved, trace,
            turn, latest_buff, direct_grants, manual_cast_buffs, extra_effects, chain_actions, buff_replay_length,
            current_buff_replay, action_reviews, ally_ice_proofs, makiatto_direct_proofs, callbacks
        ) = clone_checkpoint(saved)
        # Never reuse a closure from another path; it must see this branch's cells.
        callbacks.effect_resolver = callback_effect_resolver
        buff_checkpoint.source, buff_checkpoint.variant = fresh_source, fresh_variant
    for e in _events(events[start:] if start else events, _prefix_count=start,
                     _last=events[start-1]['occurrence'] if start else 0):
        kind, n = e.get('event'), e['occurrence']
        if kind!='optional_hit_observation' and not (kind==ROSTER_SUPPORT_EVENT and 'reviewed_grenade_index' in e):
            grenade_support_window = None
        if kind == 'optional_hit_observation':
            _shape(e, ('event','occurrence','hit_occurrence','observation') + (('skill_id',) if 'skill_id' in e else ()))
            hit_id = _int(e['hit_occurrence'],1,n-1,'조건부 타격')
            origin = hit_ids.get(hit_id)
            skipped = skipped_optional_hits.get(hit_id)
            if origin is not None and origin['kind'] in OPTIONAL_HITS and origin['turn']==turn:
                unit = origin['hit']['attacker_id']
            elif skipped is not None and skipped[1]==turn:
                unit = skipped[0]
            else:
                raise ValueError('동일 턴 확인된 조건부 지원/재시전 타격 필요')
            raw_observation_kind = e['observation'].get('event') if isinstance(e['observation'],dict) else None
            bound = bind_hit_observation(e['observation'],hit_id,unit,n)
            if 'skill_id' in e:
                variant = _int(e['skill_id'],1,10**9,'조건부 타격 스킬')
                if variant not in support_variants.get(hit_id, ()):
                    raise ValueError('페리티아 등록 변형 지원 전용 확인 필요')
                variant_key = (hit_id,variant,raw_observation_kind)
                if variant_key in variant_observations:
                    raise ValueError('변형 지원 효과 중복 확인 금지')
                variant_observations.add(variant_key)
                if origin is not None and origin['hit']['selection']['skill_id'] != variant:
                    trace.append(dict(event=kind,occurrence=n,unit_id=unit,hit_occurrence=hit_id,skipped='support_variant_not_selected'))
                    continue
                if skipped is not None:
                    trace.append(dict(event=kind,occurrence=n,unit_id=unit,hit_occurrence=hit_id,skipped='origin_hit_skipped',observation_event=bound['event']))
                    continue
            e = bound
            key = (hit_id,raw_observation_kind)
            if key in optional_observations:
                raise ValueError('조건부 타격 효과 중복 확인 금지')
            optional_observations.add(key)
            if skipped is not None:
                trace.append(dict(event=kind,occurrence=n,unit_id=unit,hit_occurrence=hit_id,
                                  skipped='origin_hit_skipped',observation_event=e['event']))
                continue
            kind = e['event']
        info = dict(occurrence=n, event=kind)
        if sleepwalking_night_pending and kind=='confirmed_turn_start':
            raise ValueError('몽유 밤 후속 공격 이전 턴 종료 금지')
        if grenade_pending and kind in ('confirmed_turn_start','team_action_review'):
            raise ValueError('몽유 유탄 행동 종료 누락')
        if overflow.get('pending') is not None and kind != sf.OVERFLOW_SELECT:
            raise ValueError('다인 회복 시전 직후 대상 선택 필요')
        if kind == sf.OVERFLOW_SELECT:
            _shape(e, ('event','occurrence','unit_id','recipient_id','cast_occurrence'))
            if ('multi' not in overflow or e['unit_id']!=overflow['source'] or
                    type(e['unit_id']) is not int or type(e['cast_occurrence']) is not int or
                    type(e['recipient_id']) is not int or e['recipient_id'] not in overflow['multi'] or
                    overflow['pending'] is None or e['cast_occurrence']!=overflow['pending']):
                raise ValueError('동일 시전의 다인 회복 대상 필요')
            info['nominal_overflow_grant'] = sf.overflow_grant(overflow['multi'][e['recipient_id']],turn,n)
            info['recipient_id'] = e['recipient_id']
            overflow['pending'] = None
        elif kind == sf.OVERFLOW_START:
            fields = sf.overflow_fields(e)
            _shape(e, ('event','occurrence','unit_id','recipient_id','target_id')+fields)
            u, recipient, target = (_int(e[k],1,1000000,k) for k in ('unit_id','recipient_id','target_id'))
            if (turn or overflow or u not in roster or recipient not in roster or
                    roster[u]['doll_id']!=1047 or (sf.MULTI_HEALTH_FIELD not in e and (len(roster)!=2 or roster[recipient]['doll_id']!=1025)) or
                    u not in resources.initial or resources.initial[u]['key_ids'] or target in roster or
                    enemy.states or stability.states or survival.allies):
                raise ValueError('넘치는 보살핌 연구는 키 없는 고정 스프링필드/토로로 제대 필요')
            if sf.FRIENDSHIP_FIELD in e and (not talis or talis['source']!=u or talis['target']!=target):
                raise ValueError('우정 연구는 동일 제공자 및 적의 타리스 선등록 필요')
            if sf.MULTI_HEALTH_FIELD in e:
                overflow.update(sf.multi_health_init({k:e[k] for k in fields},u,recipient,target,roster[u]['rank'],talis.get('config'),roster))
            else:
                overflow.update(sf.overflow_init({k:e[k] for k in fields},u,recipient,target,roster[u]['rank'],talis.get('config')))
            info.update(unit_id=u,recipient_id=recipient,target_id=target,actual_application_confirmed=False)
        elif kind == sf.TALIS_START:
            fields = sf.talis_fields(e)
            _shape(e, ('event','occurrence','unit_id','target_id') + fields)
            cfg = {k:e[k] for k in fields}
            sf.talis_config(cfg)
            u = _int(e['unit_id'],1,1000000,'스프링필드')
            target = _int(e['target_id'],1,1000000,'추적 대상')
            if (turn or talis or u not in roster or roster[u]['doll_id']!=1047 or
                    (sf.MULTI_FIELD not in cfg and any(m['doll_id'] not in (1025,1047) for m in roster.values())) or
                    u not in resources.initial or resources.initial[u]['key_ids'] or target in roster or enemy.states or stability.states or survival.allies):
                raise ValueError('타리스 연구는 키 없는 고정 제대 및 단일 적 필요')
            talis.update(config=cfg,source=u,target=target,expiry=0,used=0,turn=0,casts=[],supports=[],triggers=set(),water_stacks=0,water_expiry=0)
            info.update(unit_id=u,target_id=target,actual_application_confirmed=False)
        elif kind == sf.TALIS_SUPPORT:
            _shape(e, ('event','occurrence','unit_id','trigger_hit'))
            u = _int(e['unit_id'],1,1000000,'타리스 제공자')
            trigger_id = _int(e['trigger_hit'],1,n-1,'지원 원인')
            trigger = hit_ids.get(trigger_id)
            if (not talis or u!=talis['source'] or not trigger or trigger['turn']!=turn or
                    trigger_id in talis['triggers'] or trigger['hit']['element']!='water' or trigger['hit']['target_id']!=talis['target']):
                raise ValueError('타리스 동일 턴 고유 탁류 원인 필요')
            h0 = trigger['hit']
            attacker = h0['attacker_id']
            if trigger['kind']=='tololo_attack':
                if h0['selection']['skill_id'] not in talis['config']['eligible_tololo_skill_ids']:
                    raise ValueError('검토 토로로 액티브 원인 필요')
            else:
                member = roster[attacker]
                cast_id = resources.latest_cast.get(attacker)
                cast = resources.casts.get(cast_id)
                if (not sf.ally_water_eligible(talis['config'],member['doll_id'],member['rank'],dict(event=trigger['kind'],hit=h0))
                        or attacker not in resources.initial or resources.initial[attacker]['key_ids']
                        or not cast or not cast_id < trigger_id or cast['turn']!=turn or cast['skill_id']!=h0['selection']['skill_id']
                        or 'replacement' in cast or trigger_id != n-1
                        or (talis['casts'] and talis['casts'][-1] > trigger_id)
                        or any(cast_id < prev < trigger_id and hit_ids[prev]['hit']['attacker_id']==attacker for prev in hit_ids)):
                    raise ValueError('다인 타리스 원인은 즉시 연결된 키 없는 단일 액티브 시전 필요')
            talis['triggers'].add(trigger_id)
            if trigger['kind'] != 'tololo_attack':
                talis.setdefault('generic_casts',set()).add(cast_id)
            rank = roster[u]['rank']
            from .support_springfield import TALIS_OBSERVATIONS
            rate, stable, limit, available = TALIS_OBSERVATIONS[rank]
            if talis['turn']!=turn:
                talis.update(turn=turn,used=0)
            if not available or turn>=talis['expiry'] or talis['used']>=limit:
                info.update(unit_id=u,trigger_hit=trigger_id,skipped='rank' if not available else 'inactive' if turn>=talis['expiry'] else 'limit')
            else:
                cfg = talis['config']
                sid = 104708030 if rank==6 else 104708010
                provider_max_hp = int(overflow['friendship']['provider_maximum']) if 'friendship' in overflow else cfg['provider_max_hp']
                h = dict(attacker_id=u,target_id=talis['target'],selection=dict(rank=rank,skill_id=sid),component_index=0,
                    element='water',attack_type='single',panel=dict(attack=provider_max_hp,crit_rate=cfg['crit_rate'],crit_damage=cfg['crit_damage']),
                    target_base_defense=trigger['hit']['target_base_defense'],weakness_count=cfg['weakness_count'],cover_multiplier=cfg['cover_multiplier'],
                    other_effects=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0))
                provenance = dict(trigger_hit=trigger_id,provider_max_hp=provider_max_hp,rate_permille=rate,
                    nominal_stability_damage=stable,actual_application_confirmed=False)
                if rank == 6 and sf.WATER_FIELD in cfg:
                    previous = talis['water_stacks'] if turn < talis['water_expiry'] else 0
                    talis.update(water_stacks=min(3, previous+1), water_expiry=turn+2)
                    info['nominal_talis_water_grant'] = dict(before=previous, after=talis['water_stacks'],
                        expires_before_turn=talis['water_expiry'], actual_application_confirmed=False)
                append_hit(h,n,kind,special(h,u,sid,rate,0,'nominal_talis_max_hp',provenance,{}))
                if 'friendship' in overflow:
                    info['nominal_talis_heal'] = sf.friendship_support_heal(overflow['multi'][attacker] if 'multi' in overflow else overflow,rate,turn,n)
                talis['used']+=1
                talis['supports'].append(n)
                used_support.add((u,trigger_id))
                info.update(unit_id=u,receipt=provenance)
        elif kind == sf.START:
            _shape(e, ('event','occurrence','unit_id','target_id') + sf.FLAGS)
            sf.validate_flags({k:e[k] for k in sf.FLAGS})
            u = _int(e['unit_id'],1,1000000,'스프링필드')
            target = _int(e['target_id'],1,1000000,'대상')
            if (turn or springfield_info or u not in roster or roster[u]['doll_id']!=1047 or
                    u not in resources.initial or resources.initial[u]['key_ids'] or target in roster or target in stability.states or target in enemy.states):
                raise ValueError('전투 시작 전 키 없는 스프링필드 및 고정 적 필요')
            springfield_info.update(source_unit_id=u,target_id=target,rate=sf.info_rate(roster[u]['rank']),
                expires_before_turn=0,source_hit_occurrence=None,used_casts=set(), grants=[])
            info.update(unit_id=u,target_id=target,actual_application_confirmed=False)
        elif kind == 'team_action_review':
            review = review_team_actions(e, turn, resources, survival, q_state, t_state,
                                         open_action, maki_pending, klukai_casts)
            action_reviews.append(dict(occurrence=n, **review))
            info.update(unit_id=review['unit_id'], candidate_count=len(review['candidates']))
        elif kind in ('peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed'):
            if _int(e.get('target_id'),1,1000000,'외부 적 대상') in summons.instances:
                raise ValueError('소환물과 외부 대상 ID 충돌')
            enemy.validate_target(e['target_id'])
            info.update(callbacks.apply(e, turn, hit_ids, survival.allies, keys.loadouts, callback_snapshot(e)))
            enemy.register_hit(n, turn, info['target_id'], info['unit_id'], kind)
        elif kind == STATUS_FORECAST_EVENT:
            if _int(e.get('target_id'),1,1000000,'외부 적 대상') in summons.instances:
                raise ValueError('소환물과 외부 대상 ID 충돌')
            info.update(callbacks.forecast_status(e, turn, hit_ids, survival.allies, keys.loadouts, callback_snapshot(e),
                                                  target_dead=e['target_id'] in enemy.states and enemy.states[e['target_id']]['hp']==0))
        elif kind == TYPED_EVENT:
            if _int(e.get('target_id'), 1, 1000000, '외부 적 대상') in summons.instances:
                raise ValueError('소환물과 외부 대상 ID 충돌')
            enemy.validate_target(e['target_id'])
            info.update(callbacks.apply_typed(e, turn, survival.allies, callback_snapshot(e)))
            enemy.register_hit(n, turn, info['target_id'], info['unit_id'], kind)
        elif kind == EXTRA_ATTACK_EVENT:
            if _int(e.get('target_id'),1,1000000,'외부 적 대상') in summons.instances:
                raise ValueError('소환물과 외부 대상 ID 충돌')
            enemy.validate_target(e['target_id'])
            info.update(callbacks.apply_extra(e,turn,survival.allies))
            enemy.register_hit(n,turn,info['target_id'],info['unit_id'],kind)
        elif kind in (CHILD_ATTACK_EVENT, COMMAND_ATTACK_EVENT):
            if _int(e.get('target_id'),1,1000000,'외부 적 대상') in summons.instances:
                raise ValueError('소환물과 외부 대상 ID 충돌')
            enemy.validate_target(e['target_id'])
            info.update((callbacks.apply_child if kind==CHILD_ATTACK_EVENT else callbacks.apply_command)(e,turn,survival.allies,resources))
            enemy.register_hit(n,turn,info['target_id'],info['unit_id'],kind)
        elif kind == MIRAGE_EVENT:
            info.update(mirages.apply(e, turn, enemy, survival, trace))
        elif kind in SUMMON_EVENTS:
            if kind == 'summon_spawn_observed' and (any(
                    h['hit']['target_id']==e.get('summon_instance_id') for h in hit_ids.values()) or any(
                    r['target_id']==e.get('summon_instance_id') for r in callbacks.receipts) or _int(e.get('summon_instance_id'),1,1000000,'소환물 인스턴스') in enemy.states):
                raise ValueError('소환물 인스턴스와 기존 외부 대상 ID 충돌')
            if kind == 'summon_attack_observed':
                enemy.validate_target(_int(e.get('target_id'),1,1000000,'외부 적 대상'))
            if kind == 'summon_attack_observed' and 'persona_observation' in e:
                target = e['target_id']
                if target not in enemy.states or enemy.last_attack.get(target, 0) > enemy.last_observation[target]:
                    raise ValueError('페르소나 타격의 최신 적 상태 관측 필요')
            info.update(summons.apply(e, turn, survival.allies, resources, lainie=survival.lainie,
                                      previous=trace[-1] if trace else None))
            if 'persona_component' in info:
                unmodeled_persona_hits.append(n)
            if kind == 'summon_attack_observed':
                enemy.register_hit(n,turn,info['target_id'],info['unit_id'],kind, summon_instance_id=info['summon_instance_id'])
        elif kind == AMBUSH_EVENT:
            u = special_unit(e,1034)
            target = _int(e.get('target_id'),1,1000000,'매복 대상')
            if (target not in enemy.states or target in summons.instances or u not in survival.allies
                    or not survival.allies[u]['hp'] or enemy.last_attack.get(target,0) > enemy.last_observation[target]):
                raise ValueError('생존 마키아토 및 최신 적 상태 관측 필요')
            enemy.validate_target(target)
            if (FOLLOWUP_STATE_FIELD in e and target in stability.states
                    and enemy.last_attack.get(target,0) > stability.last_observation[target]):
                raise ValueError('매복 이전 미처리 안정 피해 관측 필요')
            proof = None
            if ALLY_ICE_FIELD in e:
                proof = observed_ally_ice_effects(e[ALLY_ICE_FIELD],dict(attacker_id=u,target_id=target,element='ice'),
                    roster,survival.allies,survival.shield_instances.units.get(u))
                snapshot = buff_snapshot()
                active_ids = {b['buff_id'] for uid in (u,target) for b in snapshot.get(uid,{}).get('active_buffs',[])}
                if active_ids & ally_ice_overlap_ids(proof):
                    raise ValueError('매복 앨바 효과 중복 버프 비교 미지원')
            active_ids = set()
            if AMBUSH_EFFECT_FIELD in e:
                snapshot = buff_snapshot()
                active_ids = {b['buff_id'] for uid in (u,target) for b in snapshot.get(uid,{}).get('active_buffs',[])}
            ambush = observed_ambush(e,roster[u]['rank'],turn,callbacks.receipts,ally_ice_proof=proof,
                                    key_ids=keys.loadouts.get(u,{}).get('key_ids',()), active_ids=active_ids)
            callbacks.receipts.append(ambush)
            enemy.register_hit(n,turn,target,u,kind)
            info.update(ambush)
        elif kind == COUNTER_EVENT:
            u = special_unit(e, 1065)
            target = _int(e.get('target_id'), 1, 1000000, '반격 대상')
            if (target not in enemy.states or target in summons.instances
                    or u not in survival.allies or not survival.allies[u]['hp']
                    or enemy.last_attack.get(target, 0) > enemy.last_observation[target]):
                raise ValueError('생존 앨바 및 최신 적 상태 관측 필요')
            enemy.validate_target(target)
            if (FOLLOWUP_STATE_FIELD in e and target in stability.states
                    and enemy.last_attack.get(target, 0) > stability.last_observation[target]):
                raise ValueError('반격 이전 미처리 안정 피해 관측 필요')
            counter = observed_counter(e, roster[u]['rank'], turn, callbacks.receipts,
                                       shield_instances=survival.shield_instances.units.get(u))
            callbacks.receipts.append(counter)
            enemy.register_hit(n, turn, target, u, kind)
            info.update(counter)
        elif kind == 'lainie_hit_observed':
            _shape(e, ('event', 'occurrence', 'unit_id', 'target_id', 'skill_id', 'confirmed')
                   + (('formula_observation',) if 'formula_observation' in e else ()))
            u = special_unit(e, 1058)
            target = _int(e['target_id'], 1, 1000000, '관측 타격 대상')
            sid = _int(e['skill_id'], 1, 10**12, '관측 스킬')
            if (not turn or e['confirmed'] is not True or target not in enemy.states
                    or (u in survival.allies and not survival.allies[u]['hp'])
                    or (sid != NAMED_RECORD_RESET[0] and sid not in (10580101, 10580501, 10580502, 10580503, 10580701))
                    or (sid != NAMED_RECORD_RESET[0] and sid not in {r['skill_id'] for r in grades[1058, roster[u]['rank']]})
                    or (sid == NAMED_RECORD_RESET[0] and 'formula_observation' not in e)
                    or enemy.last_attack.get(target, 0) > enemy.last_observation[target]):
                raise ValueError('현재 돌파 레이니 직접 스킬 및 최신 생존 적 관측 필요')
            resources.validate_hit(u, dict(rank=roster[u]['rank'], skill_id=sid), turn)
            enemy.register_hit(n, turn, target, u, kind)
            info.update(unit_id=u, target_id=target, skill_id=sid, turn=turn, damage_scoring=False,
                        runtime_activation_confirmed=False)
            if 'formula_observation' in e:
                info['compound_component'] = observed_compound_component(revision, roster[u]['rank'], sid, e['formula_observation'])
            unmodeled_lainie_hits.append(n)
        elif kind in ENEMY_EVENTS:
            if any('toxic_duration' in v for v in acid_states.values()):
                raise ValueError('독성 수명 연구는 별도 적 HP 원장 미지원')
            info.update(enemy.apply(e, turn, summons.instances))
        elif kind in SURVIVAL_EVENTS:
            if kind in ('ally_damage_observed', 'ally_shield_instances_damage') and 'observed_enemy_attacker_id' in e:
                attacker = _int(e['observed_enemy_attacker_id'], 1, 1000000, '관측 적 공격자')
                if attacker not in enemy.states or enemy.states[attacker]['hp'] == 0 or enemy.last_attack.get(attacker, 0) > enemy.last_observation[attacker]:
                    raise ValueError('최신 생존 적 공격자 관측 필요')
                info.update(survival.apply({k:v for k,v in e.items() if k != 'observed_enemy_attacker_id'},
                                           turn, previous_event=trace[-1] if trace else None))
                info['observed_enemy_attacker_id'] = attacker
            else:
                info.update(survival.apply(e, turn, previous_event=trace[-1] if trace else None))
            if kind in ('lainie_remove', 'lainie_round_end'):
                summons.sync_persona(info['unit_id'], n, info['summon_present'])
            if kind in ("ally_damage_observed", "ally_shield_instances_damage"):
                dynamic_remolding.observe_damage(info, turn)
        elif kind == 'mechty_nominal_rank6_passive_start':
            _shape(e, ('event','occurrence','unit_id','assume_patch_mode_and_team_buff_active','assume_additive_bonuses_excluded'))
            u = special_unit(e,1051)
            if (turn!=1 or rank6_passive_source is not None or hits or roster[u]['rank']!=6
                    or e['assume_patch_mode_and_team_buff_active'] is not True or e['assume_additive_bonuses_excluded'] is not True):
                raise ValueError('전투 시작 미슈티 6돌 패시브 명시 가설 필요')
            rank6_passive_source = u
            info['receipt'] = dict(source_unit_id=u,actual_application_confirmed=False)
        elif kind == 'mechty_nominal_sleepwalking_turn_start':
            flags = ('assume_active_through_horizon','assume_turn_start_after_resource_gain',
                     'assume_additive_bonuses_excluded','assume_omit_action_end_effects')
            _shape(e, ('event','occurrence','unit_id')+flags+tuple(k for k in ('grenades','assume_sleepwalking_night_followup','awaken_turn') if k in e))
            u = special_unit(e,1051)
            grenades = configure_roster_grenades(e['grenades']) if 'grenades' in e else None
            awaken = _int(e['awaken_turn'],1,4,'각성 턴') if 'awaken_turn' in e else None
            if (e['assume_omit_action_end_effects'] is not (grenades is None)
                    or e['assume_active_through_horizon'] is not (awaken is None)
                    or (awaken is not None and ('assume_sleepwalking_night_followup' in e or (u not in sleepwalking and turn!=1)))
                    or (u in sleepwalking and sleepwalking[u].get('awaken_turn')!=awaken)
                    or any(e[k] is not True for k in flags if k not in ('assume_omit_action_end_effects','assume_active_through_horizon'))
                    or ('assume_sleepwalking_night_followup' in e and e['assume_sleepwalking_night_followup'] is not True)
                    or (u in sleepwalking and (sleepwalking[u].get('grenades')!=grenades or sleepwalking[u].get('assume_sleepwalking_night_followup',False)!=e.get('assume_sleepwalking_night_followup',False)))
                    or (grenades is not None and enemy.states) or u not in resources.initial
                    or 921051 not in resources.initial[u]['key_ids'] or set(resources.initial[u]['key_ids']) & {205103,205104,901051}
                    or (sleepwalking and (u not in sleepwalking or sleepwalking[u]['turn']!=turn-1))
                    or any(b.get('buff_id') in (105107011,105107021,1051091815) for b in buffs)
                    or any(h['turn']==turn for h in hit_ids.values()) or any(c['turn']==turn for c in resources.casts.values())):
                raise ValueError('몽유 도약키 및 행동 전 연속 턴 연구 필요')
            if u in survival.allies and not survival.allies[u]['hp']:
                raise ValueError('생존 미슈티의 몽유 연구 필요')
            sleeping = awaken is None or turn<awaken
            points = resources.consume_sleepwalking_points(u,n,turn) if sleeping else 0
            cap, _, _, scalar = MECHTY_BUFF_RULES[105107011 if roster[u]['rank']<3 else 105107021]
            if not sleeping and not (turn==awaken and turn>1):
                cap = 0
            bonus = points*MECHTY_BUFF_RULES[1051091815][3]//10
            record = dict(unit_id=u,turn=turn,occurrence=n,points_consumed=points,points_after=resources.states[u]['remaining_points'],
                          excitement_stacks=points,acid_bonus_percent=bonus,sweet_sleep_stacks=cap,
                          sweet_sleep_bonus_percent=cap*scalar//10,actual_application_confirmed=False)
            if awaken is not None:
                record.update(awaken_turn=awaken,sleepwalking_active=sleeping,awakened_this_turn=turn==awaken,
                              nominal_awaken_skill_id=105109089 if turn==awaken else None,
                              nominal_extra_movement=5 if turn==awaken else 0,geometry_confirmed=False)
            if e.get('assume_sleepwalking_night_followup') is True:
                record['assume_sleepwalking_night_followup'] = True
            if grenades is not None:
                record['grenades'] = dict(grenades)
            sleepwalking[u] = record
            sleepwalking_events.append(record)
            info['receipt'] = record
        elif kind == 'mechty_nominal_grenade_action_end':
            _shape(e, ('event','occurrence','unit_id','cast_occurrence'))
            u = special_unit(e,1051)
            cast_id = _int(e['cast_occurrence'],1,n-1,'몽유 유탄 시전 번호')
            active = sleepwalking.get(u,{})
            cfg = active.get('grenades')
            direct = [h for i,h in hit_ids.items() if cast_id<i<n and h['kind']=='confirmed_hit'
                      and h['hit']['attacker_id']==u and h['turn']==turn]
            if (cfg is None or grenade_pending.get(u)!=cast_id or active['turn']!=turn
                    or resources.latest_cast.get(u)!=cast_id or len(direct)!=1 or enemy.states
                    or (u in survival.allies and not survival.allies[u]['hp'])):
                raise ValueError('몽유 유탄은 생존 단일 대상의 완료된 직접 시전 1회 필요')
            hit = direct[0]['hit']
            if hit['selection']['skill_id']!=resources.casts[cast_id]['skill_id']:
                raise ValueError('몽유 유탄 원인 시전 불일치')
            if any(h['hit']['target_id']!=hit['target_id'] for i,h in hit_ids.items() if cast_id<i<n):
                raise ValueError('몽유 유탄 단일 대상 연구 필요')
            area,basic = (1051090811,1051090813) if roster[u]['rank']<4 else (1051090851,1051090853)
            first = cfg['first_kind']
            other = 'basic' if first=='area' else 'area'
            shots = []
            for i in range(active['sweet_sleep_stacks']):
                variant = first if i%2==0 else other
                shots.append(dict(index=i+1,kind=variant,skill_id=area if variant=='area' else basic))
            if 'panel_formula' in cfg:
                # Keep the auxiliary damage outside the direct-hit/trigger ledger.
                # Only the cast panel and start defense are shared; never copy
                # the parent skill's type-specific or dynamic key effects.
                source = hits[direct[0]['index']]
                formula_hits, formula_receipts = [], {}
                for shot in shots:
                    variant = shot['kind']
                    operands = cfg['panel_formula'][variant]
                    effects = dict(operands['other_effects'])
                    with localcontext() as ctx:
                        ctx.prec = 256
                        effects['damage_bonus_percent'] = _number(effects['damage_bonus_percent'],'유탄 피해') + active['acid_bonus_percent'] + active['sweet_sleep_bonus_percent']
                    h = dict(attacker_id=u,target_id=hit['target_id'],selection=dict(rank=roster[u]['rank'],skill_id=shot['skill_id']),
                             component_index=0,element='acid',attack_type='area' if variant=='area' else 'single',
                             panel=source['panel'],target_base_defense=source['target_base_defense'],
                             weakness_count=operands['weakness_count'],cover_multiplier=operands['cover_multiplier'],other_effects=effects)
                    formula_receipts[len(formula_hits)] = special(h,u,shot['skill_id'],COEFFICIENT,0,
                        'mechty_nominal_grenade_panel_formula','RC421_reviewed_literal_candidate',{},attack_type=h['attack_type'])
                    h, passive = rank6_passive_damage(h,'mechty_nominal_grenade')
                    if passive is not None:
                        shot['nominal_mechty_rank6_passive'] = passive
                    formula_hits.append(dict(h,after_occurrence=latest_buff))
                projected = _compare_team_buff_damage(revision=revision,members=members,model=MODEL,
                    events=buffs,hits=formula_hits,resolved=formula_receipts,
                    _validated_buff_replay=validated_buff_replay())
                for shot, projection in zip(shots,projected['hits']):
                    shot.update(assumed_damage=projection['after']['expected_damage'],before_damage=projection['before']['expected_damage'],
                                formula=projection)
            else:
                if rank6_passive_source is not None:
                    raise ValueError('6돌 패시브와 유탄 병용은 패널 공식 필요')
                for shot in shots:
                    shot['assumed_damage'] = cfg[shot['kind']+'_damage']
            with localcontext() as ctx:
                ctx.prec = 256
                record = dict(unit_id=u,turn=turn,occurrence=n,cast_occurrence=cast_id,target_id=hit['target_id'],
                              shots=shots,assumed_damage=sum(h['assumed_damage'] for h in shots),
                              actual_application_confirmed=False)
                if 'panel_formula' in cfg:
                    record.update(before_damage=sum(h['before_damage'] for h in shots),damage_mode='panel_formula',
                                  coefficient_permille=COEFFICIENT,panel=dict(source['panel']),
                                  defense_snapshot='action_start',buff_snapshot='action_end')
            grenade_events.append(record)
            if cfg.get('assume_positive_grenades_count_for_klukai') is True:
                for shot in shots:
                    if shot['assumed_damage'] <= 0:
                        continue
                    for owner, counter in klukai_counter.items():
                        if counter['target_id'] != hit['target_id']:
                            raise ValueError('유탄 산성 누적 동일 단일 적 필요')
                        if owner in survival.allies and not survival.allies[owner]['hp']:
                            continue
                        advance_klukai_counter(owner,n,'ally_acid_grenade_damage',1)
                        klukai_counter_events[-1]['grenade_index'] = shot['index']
            if cfg.get('assume_area_grenade_triggers_support') is True:
                grenade_support_sources[n] = record
                grenade_support_window = n
            del grenade_pending[u]
            info['receipt'] = record
        elif kind == 'klukai_nominal_counter_start':
            _shape(e, ('event','occurrence','unit_id','initial_counter','target_id','assume_positive_hits') + (('strong_acid',) if 'strong_acid' in e else ()))
            u = _int(e['unit_id'],1,1000000,'클루카이 인형')
            if (turn or u not in resources.initial or roster[u]['doll_id']!=1052 or u in klukai_counter
                    or 205205 in resources.initial[u]['key_ids']
                    or e['assume_positive_hits'] is not True):
                raise ValueError('클루카이 기본 결전기 명목 누적 초기화 필요')
            sid = 10520401 if roster[u]['rank']<3 else 10520402 if roster[u]['rank']<6 else 10520403
            if not any(c['skill_id']==sid for c in resources.states[u]['cooldowns']):
                raise ValueError('기본 결전기 초기 쿨타임 필요')
            target = _int(e['target_id'],1,1000000,'단일 적')
            if target in roster:
                raise ValueError('명목 누적의 단일 적은 제대원이 아니어야 함')
            klukai_counter[u] = dict(counter=_int(e['initial_counter'],0,2,'초기 누적'),
                target_id=target, ultimate_skill_id=sid)
            if 'strong_acid' in e:
                cfg = e['strong_acid']
                if acid_states:
                    raise ValueError('강산 연구 소유자 중복 금지')
                acid_states[u] = configure_roster_acid(cfg,roster[u]['rank'])
                if 'toxic_duration' in acid_states[u] and (enemy.states or any(b.get('buff_id') in (340700,340701,340702,340703) for b in buffs)):
                    raise ValueError('독성 수명 연구와 수동 독성/적 HP 원장 중복 금지')
            if roster[u]['rank']==6 and 'global_research' not in acid_states.get(u,{}):
                raise ValueError('6돌 누적 연구는 명시 전역 가설 필요')
            info.update(unit_id=u, nominal_counter=klukai_counter[u]['counter'])
        elif kind in ('klukai_nominal_acid_action_start','klukai_nominal_acid_action_end'):
            _shape(e, ('event','occurrence','unit_id'))
            u = _int(e['unit_id'],1,1000000,'행동 인형')
            if not acid_states or not turn or u not in roster or (turn!=1 and not all('duration' in s for s in acid_states.values())):
                raise ValueError('동일 턴 강산 행동 연구 필요')
            owner = next(iter(acid_states))
            if kind.endswith('_start'):
                if acid_action is not None:
                    raise ValueError('강산 행동 중복 시작')
                acid_action = dict(unit_id=u,stacks=acid_states[owner]['stacks'],counter_index=len(klukai_counter_events))
            else:
                if acid_action is None or acid_action['unit_id']!=u:
                    raise ValueError('강산 행동 종료 불일치')
                before, after = finish_acid_action(owner,n,klukai_counter_events[acid_action['counter_index']:])
                info.update(stacks_before=before,stacks_after=after)
                if 'global_primary' in acid_action:
                    primary, cast_id = acid_action['global_primary']
                    state = acid_states[owner]
                    target = klukai_counter[owner]['target_id']
                    if (owner!=u or enemy.states or (u in survival.allies and not survival.allies[u]['hp'])
                            or not drift_primary_casts[cast_id]['result_seen'] or not klukai_casts.get(u,{}).get('closed')):
                        raise ValueError('6돌 전역 연구는 종료된 단일 생존 적 결전기 필요')
                    stacks,duration = state['stacks'],state['duration']
                    numerator = state['attack_basis']*120*stacks*state['factor_permille']
                    # A field activation is not an enemy action and never decrements duration.
                    if stacks:
                        acid_ticks.append(dict(unit_id=u,target_id=target,occurrence=n,before_turn=turn,
                            cause='rank6_global_tick',cast_occurrence=cast_id,stacks_before=stacks,duration_before=duration,
                            stacks_after=stacks,duration_after=duration,assumed_damage=numerator//1000000,
                            exact_damage_numerator=numerator,exact_damage_denominator=1000000,
                            attack_basis=state['attack_basis'],factor_permille=state['factor_permille'],actual_application_confirmed=False))
                    if state['toxic_duration']:
                        burst = dict(unit_id=u,target_id=target,occurrence=primary,activation_occurrence=n,turn=turn,
                            cast_occurrence=cast_id,skill_id=10520403,cause='rank6_global_forced',actual_application_confirmed=False)
                        price_toxic_burst(burst,state['global_research'],hits[hit_ids[primary]['index']],u,target,6)
                        toxic_bursts.append(burst)
                    info['nominal_rank6_global'] = dict(cast_occurrence=cast_id,primary_hit=primary,
                        stacks=stacks,toxic_duration=state['toxic_duration'],duration_step=False,
                        actual_application_confirmed=False)
                acid_action = None
        elif kind in RESOURCE_EVENTS:
            if 'chain_extra_action_grant' in e:
                # Strip only the wrapper; the existing cast validator still owns all costs/cooldowns.
                grant = chain_actions.validate_cast(e, turn, survival)
                info.update(resources.apply({k:v for k,v in e.items() if k!='chain_extra_action_grant'}, turn, hit_ids, survival, stability, enemy, buffs))
                info['chain_extra_action_use'] = chain_actions.consume(e, grant)
            else:
                info.update(resources.apply(e, turn, hit_ids, survival, stability, enemy, buffs))
            if kind == sf.CYCLE_END and e['hypothesis'].get(sf.SELF_HEAL_FLAG):
                heal = sf.multi_friendship(overflow,sf.cycle_self_heal,talis,e['unit_id'],turn,n) if 'multi' in overflow else sf.cycle_self_heal(overflow,talis,e['unit_id'],turn,n)
                if heal is not None:
                    info['nominal_talis_self_heal'] = heal
            if kind == "team_resource_start":
                keys.validate_resource_keys(e["unit_id"], e["key_ids"])
            elif kind == "team_resource_event" and e["receipt"]["event"] == "confirmed_skill_cast":
                source = e["unit_id"]
                sid = e['receipt']['skill_id']
                if overflow and source==overflow['source'] and sid in (10470701,10470702):
                    if sid!=sf.overflow_skill(roster[source]['rank']) or 'replacement' in resources.casts[n]:
                        raise ValueError('현재 돌파 어디든지 보듬길 시전 필요')
                    if 'multi' in overflow:
                        overflow['pending'] = n
                    else:
                        info['nominal_overflow_grant'] = sf.overflow_grant(overflow,turn,n)
                if talis and source==talis['source'] and sid in (10470401,10470402,10470403):
                    rank = roster[source]['rank']
                    if sid!=sf.talis_skill(rank) or 'replacement' in resources.casts[n]:
                        raise ValueError('타리스 기본 수호의 길 시전 필요')
                    talis['expiry'] = turn+(3 if rank>=5 else 2)
                    talis['casts'].append(n)
                    if 'friendship' in overflow:
                        info['nominal_friendship_grant'] = sf.multi_friendship(overflow,sf.friendship_grant,turn,n) if 'multi' in overflow else sf.friendship_grant(overflow,turn,n)
                    info['nominal_talis_summon'] = dict(expires_before_turn=talis['expiry'],actual_application_confirmed=False)
                burst_sid = 10510501 if roster[source]['rank']<4 else 10510502
                night_sid = 10510701 if roster[source]['rank']<3 else 10510702
                combined_night = sleepwalking.get(source,{}).get('assume_sleepwalking_night_followup') is True and sid==night_sid
                if source in sleepwalking and (sleepwalking[source]['turn']!=turn or (sid not in (10510101,burst_sid) and not combined_night)):
                    raise ValueError('몽유 연구 미지원 시전 또는 턴 시작 누락')
                if grenade_pending:
                    raise ValueError('몽유 유탄 이전 행동 종료 누락')
                if sleepwalking_night_pending:
                    if sleepwalking_night_pending.get(source)!=turn or sid!=burst_sid:
                        raise ValueError('몽유 밤 직후 드림 버스트 필요')
                    del sleepwalking_night_pending[source]
                if combined_night:
                    sleepwalking_night_pending[source] = turn
                elif source in sleepwalking and sleepwalking[source].get('sleepwalking_active',True) and 'grenades' in sleepwalking[source]:
                    grenade_pending[source] = n
                if roster[source]["doll_id"] == 1051 and e["receipt"]["skill_id"] == (10510701 if roster[source]["rank"] < 3 else 10510702):
                    guardian_cast_turns[source] = turn
        elif kind in EQUIPMENT_EVENTS:
            info.update(equipment.apply(e, turn, hit_ids, enemy=enemy))
        elif kind in REMOLDING_EVENTS:
            info.update(dynamic_remolding.apply(e, turn, hit_ids, survival))
        elif kind in PHENOMENON_EVENTS:
            info.update(phenomena.apply(e, turn, hit_ids, survival))
        elif kind in KEY_EVENTS:
            info.update(keys.apply(e, turn, hit_ids, resources))
        elif kind in STATE_EVENTS:
            if kind == "peritya_cooldown_receipt" and type(e.get("unit_id")) is int and e["unit_id"] in resources.initial:
                raise ValueError("일반 지수 원장의 페리티아 감소 경로 사용 필요")
            info.update(stability.apply(e, turn, hit_ids, survival, [*callbacks.receipts, *summons.attacks], last_attacks={target: max(enemy.last_attack.get(target, 0), enemy.last_source_attack.get(target, 0))
                for target in enemy.last_attack.keys() | enemy.last_source_attack.keys()}))
        elif kind in CHAIN_EVENTS:
            validate_chain_event(e, sequence=True)
            unit = e['unit_id']
            if not turn or unit not in roster or survival.allies.get(unit,{}).get('hp')==0:
                raise ValueError('턴 및 생존한 등록 인형 필요')
            buffs.append(e)
            latest_buff = n
            if kind == EFFECT_EVENT:
                # Validate the exact live source generation before applying a resource change.
                state = validated_buff_replay()
                ref = state['history'][-1]['chain_effect_reference']
                info.update(unit_id=unit, chain_effect_reference=ref, automatic_activation_confirmed=False)
                if e['opcode']==7:
                    info['chain_gauge_change'] = resources.apply_chain_gauge(e, ref, turn, survival)
                elif e['opcode']==17:
                    info['chain_action_observation'] = chain_actions.observe(e, ref, turn, survival)
                elif e['opcode']==24:
                    info.update(raw_actor_operand=e['raw_actor_operand'], summon_creation_confirmed=False, damage_confirmed=False)
                elif e['opcode']==1:
                    info['chain_damage_change'] = enemy.apply_chain_damage(e, turn, summons.instances)
                elif e['opcode'] in (2,4):
                    info['chain_stability_change'] = stability.apply_chain_stability(e, enemy, survival, summons.instances)
                elif e['opcode']==3:
                    info['chain_heal_change'] = survival.apply_chain_heal(e)
                elif e['opcode']==8:
                    info['chain_cooldown_change'] = resources.apply_chain_cooldown(e, ref, turn, survival)
            else:
                info.update(unit_id=unit,recipient_id=e['recipient_id'],automatic_activation_confirmed=False)
        elif kind == EXTRA_EFFECT_EVENT:
            receipt, observed = extra_effects.apply(e,turn,survival)
            if observed is not None:
                resources.validate_gain_buff(observed,turn)
                buffs.append(observed)
                latest_buff = n
            info.update(receipt)
        elif kind in BOUND_BUFF_EVENTS:
            observed = bind_direct_grant(e, resources, turn, direct_grants, manual_cast_buffs)
            resources.validate_gain_buff(observed, turn)
            buffs.append(observed)
            latest_buff = n
            info.update(unit_id=e['unit_id'], cast_occurrence=e['cast_occurrence'],
                        buff_id=observed['buff_id'], recipient_id=observed['recipient_id'],
                        source_skill_id=observed['source_skill_id'], command_index=observed['command_index'],
                        automatic_activation_confirmed=False)
        elif kind in BUFF_EVENTS:
            if sleepwalking and e.get('buff_id') in (105107011,105107021,1051091815):
                raise ValueError('몽유 수동 버프와 명목 원장 중복 금지')
            if any('toxic_duration' in v for v in acid_states.values()) and e.get('buff_id') in (340700,340701,340702,340703):
                raise ValueError('독성 수동 효과와 명목 원장 중복 금지')
            if acid_states and e.get('buff_id') in (340601,340602,340603):
                raise ValueError('강산 수동 효과와 명목 원장 중복 금지')
            validate_variant_buff_cast(e, resources, turn)
            resources.validate_gain_buff(e, turn)
            record_manual_cast_buff(e, resources, turn, direct_grants, manual_cast_buffs)
            extra_effects.record_manual(e,turn)
            buffs.append(e)
            latest_buff = n
        elif kind == 'confirmed_turn_start':
            _shape(e, ('event', 'occurrence', 'turn'))
            if open_action or maki_pending or any(c['targets'] and not c['closed'] for c in klukai_casts.values()) or any(s['extra_action_pending'] for s in t_state.values()):
                raise ValueError('진행 중 또는 대기 중 추가 행동을 먼저 확인해야 함')
            previous_turn = turn
            turn = _int(e['turn'], turn+1, 1000000, '턴')
            if previous_turn:
                for state in t_state.values():
                    if state.get('cooldown_tick_on_turn_start') and turn!=previous_turn+1:
                        raise ValueError('토로로 쿨타임 추적은 연속 턴 필요')
                    tick_cooldowns(state)
            if overflow and turn!=previous_turn+1:
                raise ValueError('넘치는 보살핌은 연속 턴만 지원')
            if 'friendship' in overflow:
                expired = sf.multi_friendship(overflow,sf.friendship_tick,turn,n) if 'multi' in overflow else sf.friendship_tick(overflow,turn,n)
                if expired is not None:
                    info['nominal_friendship_expire'] = expired
            if acid_states and any('duration' in s for s in acid_states.values()) and turn!=previous_turn+1:
                raise ValueError('강산 수명 연구는 연속 턴만 지원')
            if acid_states and turn!=1:
                if acid_action is not None or not all('duration' in s for s in acid_states.values()):
                    raise ValueError('다중 턴 강산 연구는 종료된 행동 및 명시 수명 필요')
                for u, state in acid_states.items():
                    if enemy.states or (u in survival.allies and not survival.allies[u]['hp']):
                        raise ValueError('강산 틱 연구는 생존 가정 및 별도 적 HP 원장 없음 필요')
                    stacks, duration = state['stacks'], state['duration']
                    # Fixed reference attack and factor, not a direct-hit formula.
                    numerator = state['attack_basis']*120*stacks*state['factor_permille']
                    damage = numerator//1000000
                    if state.get('toxic_duration',0):
                        toxic_before = state['toxic_duration']
                        acid_before = state['stacks']
                        state['stacks'] = min(15,acid_before+1)
                        state['duration'] = 2
                        state['toxic_duration'] = toxic_before-1
                        toxic_events.append(dict(unit_id=u,target_id=klukai_counter[u]['target_id'],occurrence=n,turn=turn,
                            cause='target_action_end',buff_id=340703 if roster[u]['rank']>=5 else 340702,
                            duration_before=toxic_before,duration_after=state['toxic_duration'],
                            stacks_before=acid_before,stacks_after=state['stacks'],actual_application_confirmed=False))
                    state['duration'] = max(0,state['duration']-1)
                    if not state['duration']:
                        state['stacks'] = 0
                    acid_ticks.append(dict(unit_id=u,target_id=klukai_counter[u]['target_id'],occurrence=n,
                        before_turn=turn,stacks_before=stacks,duration_before=duration,
                        stacks_after=state['stacks'],duration_after=state['duration'],
                        assumed_damage=damage,exact_damage_numerator=numerator,exact_damage_denominator=1000000,
                        attack_basis=state['attack_basis'],factor_permille=state['factor_permille'],actual_application_confirmed=False))
            counter_start = len(klukai_counter_events)
            mirages.turn_start(turn, n)
            klukai_casts.clear()
            for state in peritya_state.values():
                state['used'] = 0
            for u in q:
                q[u].append(e)
                q_state[u] = mechanic(u, 'support_replay', q[u], q_state[u])
            info['turn'] = turn
            for u in klukai_counter:
                if 205201 in resources.initial[u]['key_ids'] and (u not in survival.allies or survival.allies[u]['hp']>0):
                    advance_klukai_counter(u,n,'single_enemy_turn_start',2)
            for u in acid_states:
                finish_acid_action(u,n,klukai_counter_events[counter_start:])
            if q_state:
                info['qiongjiu_support_reset'] = [dict(unit_id=u, remaining=v['limit']-v['used']) for u,v in sorted(q_state.items())]
        elif kind == 'confirmed_hit':
            _shape(e, ('event', 'occurrence', 'hit') + tuple(k for k in (ALLY_ICE_FIELD, DIRECT_EFFECT_FIELD) if k in e))
            validate_hit_shape(e['hit'])
            if _int(e['hit']['attacker_id'], 1, 1000000, '공격자') in t:
                raise ValueError('토로로는 확인된 행동 및 공격 경로 사용 필요')
            u = e['hit']['attacker_id']
            if resources.latest_cast.get(u) in talis.get('generic_casts',()):
                raise ValueError('다인 타리스 연결 시전의 추가 직접 타격 미지원')
            if u in daiyan_states:
                raise ValueError('대연 스택 재생 시작 후 명시적 고유 피해 경로 필요')
            if u in maki_pending or (u in klukai_casts and klukai_casts[u]['targets'] and not klukai_casts[u]['closed']):
                raise ValueError('진행 중인 고유 공격 먼저 종료 필요')
            # An unrelated confirmed attack closes an unused recast opportunity.
            klukai_casts.pop(u, None)
            capture_ally_ice(e, u)
            if DIRECT_EFFECT_FIELD in e and e['hit']['selection']['skill_id'] in SKILL_CRITICAL_CHAINS:
                raise ValueError('한파는 고유 연속 공격 경로 필요')
            capture_makiatto_direct(e, u)
            append_hit(e['hit'], n, kind)
            if 'multi' in overflow and u in overflow['multi'] and sf.ally_water_eligible(talis['config'],roster[u]['doll_id'],roster[u]['rank'],e):
                cast_id = resources.latest_cast.get(u)
                cast = resources.casts.get(cast_id)
                if (not cast or cast['turn']!=turn or cast['skill_id']!=e['hit']['selection']['skill_id'] or 'replacement' in cast or cast_id in overflow['generic_heals']):
                    raise ValueError('다인 회복은 선언된 단일 탁류 시전 1회만 지원')
                overflow['generic_heals'].add(cast_id)
                heal = sf.overflow_after_attack(overflow['multi'][u],turn,n)
                if heal is not None:
                    info['nominal_overflow_heal'] = heal
            if springfield_info and u == springfield_info['source_unit_id'] and e['hit']['selection']['skill_id'] in sf.FALSE_INFO_OBSERVATIONS:
                h = e['hit']
                sid = sf.info_skill(roster[u]['rank'])
                cast_id = resources.latest_cast.get(u)
                cast = resources.casts.get(cast_id)
                if (h['selection']['skill_id'] != sid or h['element'] != 'water' or h['attack_type'] != 'single' or h['component_index'] != 0 or
                        not cast or cast['skill_id'] != sid or cast['turn'] != turn or 'replacement' in cast or cast_id in springfield_info['used_casts']):
                    raise ValueError('거짓 정보는 동일 턴의 미사용 기본 정보 전술 시전 필요')
                springfield_info['used_casts'].add(cast_id)
                springfield_info['grants'].append(n)
                springfield_info.update(source_hit_occurrence=n,expires_before_turn=turn+2)
                info['nominal_springfield_false_info_grant'] = dict(target_id=h['target_id'],bonus_percent=springfield_info['rate'],expires_before_turn=turn+2,actual_application_confirmed=False)
        elif kind == 'klukai_drift_primary':
            _shape(e, ('event','occurrence','unit_id','cast_occurrence','hit'))
            u = special_unit(e,1052)
            cast_id = _int(e['cast_occurrence'],1,n-1,'결전기 시전')
            cast = resources.casts.get(cast_id)
            if (not cast or cast['unit_id'] != u or cast['turn'] != turn or resources.latest_cast.get(u) != cast_id or
                    'replacement' in cast or cast_id in drift_primary_casts or (roster[u]['rank']==6 and 'global_research' not in acid_states.get(u,{})) or
                    cast['skill_id'] != (10520401 if roster[u]['rank'] < 3 else 10520402 if roster[u]['rank'] < 6 else 10520403) or
                    205205 in resources.initial[u]['key_ids']):
                raise ValueError('동일 턴 미사용 기본 결전기 시전 필요')
            h = e['hit']
            validate_hit_shape(h)
            if h['element'] != 'acid':
                raise ValueError('결전기 산성 피해 필요')
            sid = cast['skill_id']
            child = SKILL_RECAST_ELIGIBILITY[sid][0]
            provenance = dict(parent_skill_id=sid, child_skill_id=child, cast_occurrence=cast_id,
                              raw_coefficient=1000, displayed_bonus_applied=False, cover_ignore_auto_applied=False)
            append_hit(h,n,kind,special(h,u,child,1000,0,'nominal_drift_base_component',provenance,{},attack_type='area'))
            drift_primary_casts[cast_id] = dict(target_id=h['target_id'], result_seen=False)
            if sid==10520403 and 'global_research' in acid_states.get(u,{}):
                if acid_action is None or acid_action['unit_id']!=u or 'global_primary' in acid_action:
                    raise ValueError('6돌 전역 발동의 단일 결전기 행동 필요')
                acid_action['global_primary'] = (n,cast_id)
            hit_ids[n]['drift_parent_skill_id'] = sid
            hit_ids[n]['source_skill_category'] = direct_skill_category(1052,roster[u]['rank'],dict(rank=roster[u]['rank'],skill_id=sid))
            info.update(unit_id=u, receipt=provenance)
        elif kind == 'makiatto_second_hit_skipped_observed':
            _shape(e, ('event','occurrence','unit_id','first_hit'))
            u = special_unit(e,1034)
            first_id = _int(e['first_hit'],1,n-1,'첫 타격')
            if maki_pending.get(u)!=first_id:
                raise ValueError('대기 중인 첫 타격 필요')
            target = hit_ids[first_id]['hit']['target_id']
            if target not in enemy.states or enemy.states[target]['hp']!=0:
                raise ValueError('두 번째 타격 생략의 처치 대상 관측 필요')
            del maki_pending[u]
            info.update(unit_id=u,first_hit=first_id,target_id=target,skipped='target_dead',automatic_rule_confirmed=False)
        elif kind in ('makiatto_first_hit', 'makiatto_second_hit'):
            _shape(e, ('event', 'occurrence', 'unit_id', 'hit')
                   + (('first_hit',) if kind == 'makiatto_second_hit' else ())
                   + tuple(k for k in (ALLY_ICE_FIELD, DIRECT_EFFECT_FIELD) if k in e))
            u = special_unit(e, 1034)
            h = e['hit']
            validate_hit_shape(h)
            _shape(h['selection'], ('rank', 'skill_id'))
            sid = rank_skill(u, h['selection']['skill_id'])
            if sid not in SKILL_CRITICAL_CHAINS or h['element'] != 'ice':
                raise ValueError('마키아토 검토된 한파 치명 연계 필요')
            first, second, bonus, rate, critical, source = SKILL_CRITICAL_CHAINS[sid]
            provenance = dict(source_buff_id=source)
            if kind == 'makiatto_first_hit':
                if u in maki_pending:
                    raise ValueError('이전 치명 연계 종료 필요')
                receipt = special(h, u, sid, first, 0, 'confirmed_critical_first', provenance,
                                  dict(crit_damage_bonus_pp=Decimal(bonus)/10))
                if second:
                    maki_pending[u] = n
            else:
                first_id = _int(e['first_hit'], 1, n-1, '첫 타격')
                if not second or maki_pending.get(u) != first_id:
                    raise ValueError('대기 중인 첫 타격 필요')
                origin = hit_ids[first_id]
                if (origin['index'] in makiatto_direct_proofs) != (DIRECT_EFFECT_FIELD in e):
                    raise ValueError('한파 두 타격의 직접 효과 관측 범위 일치 필요')
                if origin['hit']['selection'] != h['selection'] or origin['hit']['target_id'] != h['target_id']:
                    raise ValueError('같은 스킬과 대상의 치명 연계 필요')
                provenance['first_hit'] = first_id
                receipt = special(h, u, sid, second, 0, 'confirmed_critical_second', provenance, {})
                receipt['conditional_critical'] = dict(first_index=origin['index'], effects=dict(
                    crit_rate_bonus_pp=Decimal(rate)/10, crit_damage_bonus_pp=Decimal(critical)/10))
                del maki_pending[u]
            capture_ally_ice(e, u)
            capture_makiatto_direct(e, u)
            if kind == 'makiatto_second_hit' and len(hits) in makiatto_direct_proofs:
                previous = makiatto_direct_proofs[origin['index']]['observed_chain_stacks_after']
                if previous is not None and previous != makiatto_direct_proofs[len(hits)]['chain_attack_stacks']:
                    raise ValueError('한파 첫 타격 후 스택과 두 번째 타격 전 스택 불일치')
            append_hit(h, n, kind, receipt)
            info.update(unit_id=u, receipt=provenance)
        elif kind in ('klukai_cast_result', 'klukai_recast_hit', 'klukai_recast_end', 'klukai_recast_hit_if_available', 'klukai_recast_end_if_available'):
            u = special_unit(e, 1052)
            previous_cast = klukai_casts.get(u)
            if kind == 'klukai_cast_result':
                _shape(e, ('event', 'occurrence', 'unit_id', 'skill_id', 'hit_count', 'kill_count', 'boss_hit'))
                if previous_cast and previous_cast['targets'] and not previous_cast['closed']:
                    raise ValueError('진행 중 재시전 종료 필요')
                cast_id = resources.latest_cast.get(u)
                drift = drift_primary_casts.get(cast_id)
                if drift is not None:
                    cast = resources.casts[cast_id]
                    if (cast['turn'] != turn or drift['result_seen'] or e['skill_id'] != cast['skill_id'] or
                            type(e['hit_count']) is not int or e['hit_count'] != 1 or type(e['kill_count']) is not int or e['kill_count'] != 0):
                        raise ValueError('단일 대상 결전기 최초 타격과 재시전 판정 불일치')
                    drift['result_seen'] = True
                state = {k:e[k] for k in ('skill_id', 'hit_count', 'kill_count', 'boss_hit')}
                state['recast_used'] = False
                receipt = resolve_doll_mechanics(revision=revision, doll_id=1052, rank=roster[u]['rank'],
                                                mechanic='recast_eligibility', state=state)['result']
                klukai_casts[u] = dict(occurrence=n, receipt=receipt, targets=set(), closed=False)
                if drift is not None:
                    klukai_casts[u]['drift_target'] = drift['target_id']
                info.update(unit_id=u, receipt=receipt)
            else:
                _shape(e, ('event', 'occurrence', 'unit_id', 'cast_occurrence', 'hit') if kind in ('klukai_recast_hit','klukai_recast_hit_if_available') else
                       ('event', 'occurrence', 'unit_id', 'cast_occurrence'))
                cast_id = _int(e['cast_occurrence'], 1, n-1, '원본 시전')
                if previous_cast and 'drift_target' in previous_cast and 'hit' in e:
                    h = e['hit']
                    data = previous_cast['receipt']
                    special(h,u,data['child_skill_id'],data['raw_coefficient'],0,'confirmed_recast_base_component',{}, {},attack_type='area')
                    if h['target_id'] != previous_cast['drift_target'] or h['element'] != 'acid':
                        raise ValueError('단일 대상 결전기 재시전 대상/속성 불일치')
                    if kind == 'klukai_recast_hit_if_available' and previous_cast['occurrence'] == cast_id and not previous_cast['closed']:
                        roster_recast_sources[n] = dict(unit_id=u, turn=turn, target_id=h['target_id'], cast_occurrence=cast_id)
                if (kind.endswith('_if_available') and previous_cast and previous_cast['occurrence'] == cast_id
                        and not previous_cast['closed'] and not previous_cast['receipt']['recast_available']):
                    info.update(unit_id=u, cast_occurrence=cast_id, skipped='recast_unavailable')
                    if kind == 'klukai_recast_end_if_available':
                        previous_cast['closed'] = True
                    else:
                        skipped_optional_hits[n] = (u,turn)
                    trace.append(info)
                    continue
                if not previous_cast or previous_cast['occurrence'] != cast_id or previous_cast['closed'] or not previous_cast['receipt']['recast_available']:
                    raise ValueError('현재 턴의 재시전 가능 원본 시전 필요')
                if kind in ('klukai_recast_end','klukai_recast_end_if_available'):
                    if not previous_cast['targets']:
                        raise ValueError('확인된 재시전 타격 필요')
                    previous_cast['closed'] = True
                else:
                    h = e['hit']
                    validate_hit_shape(h)
                    target = _int(h['target_id'], 1, 1000000, '재시전 대상')
                    if target in previous_cast['targets'] or h['element'] != 'acid':
                        raise ValueError('동일 재시전 중복 대상 또는 속성 불일치')
                    data = previous_cast['receipt']
                    # Displayed bonus/cover-ignore timing is not certified for the child.
                    provenance = dict(data, cast_occurrence=cast_id, displayed_bonus_applied=False,
                                      cover_ignore_auto_applied=False)
                    append_hit(h, n, kind, special(h, u, data['child_skill_id'], data['raw_coefficient'], 0,
                                                 'confirmed_recast_base_component', provenance, {}, attack_type='area'))
                    previous_cast['targets'].add(target)
                info.update(unit_id=u, cast_occurrence=cast_id, target_count=len(previous_cast['targets']))
        elif kind in ('daiyan_state_start', 'daiyan_stack_event', 'daiyan_attack'):
            u = special_unit(e, 1032)
            if kind == 'daiyan_state_start':
                _shape(e, ('event', 'occurrence', 'unit_id', 'ordinary', 'permanent'))
                if u in daiyan_streams or any(v['hit']['attacker_id']==u for v in hit_ids.values()):
                    raise ValueError('대연 초기 상태는 최초 공격 이전 1회만 가능')
                daiyan_streams[u] = dict(ordinary=e['ordinary'], permanent=e['permanent'], events=[])
                daiyan_states[u] = resolve_doll_mechanics(
                    revision=revision, doll_id=1032, rank=roster[u]['rank'], mechanic='stack_replay',
                    state=daiyan_streams[u])['result']
            elif u not in daiyan_streams:
                raise ValueError('대연 초기 스택 확인 필요')
            elif kind == 'daiyan_stack_event':
                _shape(e, ('event', 'occurrence', 'unit_id', 'stack_event'))
                sub = e['stack_event']
                if not isinstance(sub, dict) or 'occurrence' in sub:
                    raise ValueError('대연 스택 확인 이벤트 형식 오류')
                daiyan_streams[u]['events'].append(dict(sub, occurrence=n))
                daiyan_states[u] = _advance_dedicated_receipts(revision=revision, doll_id=1032, rank=roster[u]['rank'],
                    mechanic='stack_replay', state=dict(daiyan_streams[u], events=[daiyan_streams[u]['events'][-1]]),
                    previous=daiyan_states[u])
                info['receipt'] = daiyan_states[u]['events'][-1]
            else:
                _shape(e, ('event', 'occurrence', 'unit_id', 'hit'))
                h = e['hit']
                validate_hit_shape(h)
                _shape(h['selection'], ('rank', 'skill_id', 'source_buff_counts'))
                if type(h['attacker_id']) is not int or h['attacker_id'] != u or type(h['selection']['rank']) is not int or h['selection']['rank'] != roster[u]['rank'] or h['element'] != 'physical' or h['attack_type'] != 'single':
                    raise ValueError('대연 공격자·돌파·단일 물리 피해 불일치')
                selected = _select_component(revision, roster[u], h['selection'])
                if selected['mode'] != 'affine_raw_candidate' or len(selected['components']) != 1 or type(h['component_index']) is not int or h['component_index'] != 0:
                    raise ValueError('대연 검토된 일차식 단일 구성 필요')
                state = daiyan_states[u]
                bonus = Decimal(displayed_stack_bonus_permille(roster[u]['rank'], state['ordinary'], state['permanent']))/10
                provenance = dict(ordinary=state['ordinary'], permanent=state['permanent'], displayed_damage_bonus_percent=bonus,
                                  affine_operand_independently_confirmed=True)
                append_hit(h, n, kind, dict(selection=selected, effects=dict(damage_bonus_percent=bonus), provenance=provenance))
                info['receipt'] = provenance
            info.update(unit_id=u, ordinary=daiyan_states[u]['ordinary'], permanent=daiyan_states[u]['permanent'])
        elif kind == 'vector_fixed_splash':
            _shape(e, ('event', 'occurrence', 'unit_id', 'hit', 'burn_debuff_confirmed',
                       'fixed_target_ids', 'effective_attack_at_fixed_event'))
            u = special_unit(e, 1044)
            h = e['hit']
            validate_hit_shape(h)
            _shape(h['selection'], ('rank', 'skill_id'))
            sid = rank_skill(u, h['selection']['skill_id'])
            if sid not in FIXED_SPLASH or h['element'] != 'fire':
                raise ValueError('벡터 검토된 연소 스킬 필요')
            state = dict(skill_id=sid, panel=h['panel'], main_hit=dict(target_defense=h['target_base_defense'],
                         weakness_count=h['weakness_count'], cover_multiplier=h['cover_multiplier'], effects=h['other_effects']),
                         **{k:e[k] for k in ('burn_debuff_confirmed', 'fixed_target_ids', 'effective_attack_at_fixed_event')})
            receipt = resolve_doll_mechanics(revision=revision, doll_id=1044, rank=roster[u]['rank'],
                                             mechanic='fixed_splash', state=state)['result']
            if any(target['target_id'] in roster or target['target_id'] in summons.instances for target in receipt['fixed_targets']):
                raise ValueError('고정 피해는 제대 외부 적 대상만 지원')
            for target in receipt['fixed_targets']:
                enemy.validate_target(target['target_id'])
            provenance = {k:v for k,v in receipt.items() if k != 'direct_hit'}
            provenance['occurrence'] = n
            append_hit(h, n, kind, special(h, u, sid, FIXED_SPLASH[sid][0], 0,
                                          'confirmed_fixed_splash_direct', provenance, {}))
            vector_fixed.append(provenance)
            info.update(unit_id=u, receipt=provenance)
        elif kind == ROSTER_SUPPORT_EVENT:
            _shape(e, ('event','occurrence','unit_id','trigger_hit','in_range','hit','moved_before','remaining_movement') + (('leap_hit','leap_gain','leap_movement_bonus_percent') if 'leap_hit' in e else ()) + tuple(k for k in ('reviewed_source_area','reviewed_recast_source','mechty_guardian_source','reviewed_grenade_index') if k in e))
            u = _int(e['unit_id'],1,1000000,'페리티아 ID')
            trigger_id = _int(e['trigger_hit'],1,n-1,'지원 원인')
            origin = hit_ids.get(trigger_id)
            h = e['hit']
            validate_hit_shape(h)
            recast_source = 'reviewed_recast_source' in e
            grenade_source = 'reviewed_grenade_index' in e
            support_key = (u,trigger_id)
            grenade_positive = True
            if grenade_source:
                idx = _int(e['reviewed_grenade_index'],1,3,'유탄 지원 원인 번호')
                source = grenade_support_sources.get(trigger_id)
                shot = next((x for x in source['shots'] if x['index']==idx),None) if source else None
                if (recast_source or 'reviewed_source_area' in e or not source or not shot or shot['kind']!='area'
                        or source['turn']!=turn or source['unit_id']==u or source['target_id']!=h['target_id']
                        or resources.latest_cast.get(source['unit_id'])!=source['cast_occurrence']
                        or max(resources.latest_cast.values(),default=0)!=source['cast_occurrence']
                        or (acid_states and (acid_action is None or acid_action['unit_id']!=source['unit_id']))
                        or idx<=grenade_support_cursor.get(trigger_id,0) or grenade_support_window!=trigger_id):
                    raise ValueError('동일 행동의 검토된 범위 유탄 원인 필요')
                grenade_support_cursor[trigger_id] = idx
                grenade_positive = shot['assumed_damage'] > 0
                origin = source
            elif recast_source:
                source = roster_recast_sources.get(trigger_id)
                source_cast = klukai_casts.get(source['unit_id']) if source else None
                if (e['reviewed_recast_source'] is not True or not source or source['turn'] != turn or
                        source['unit_id'] == u or source['target_id'] != h['target_id'] or
                        not source_cast or source_cast['occurrence'] != source['cast_occurrence'] or source_cast['closed'] or
                        (origin is None and skipped_optional_hits.get(trigger_id) != (source['unit_id'],turn)) or
                        (origin is not None and origin['kind'] != 'klukai_recast_hit_if_available')):
                    raise ValueError('동일 시전의 검토된 기본 결전기 재시전 원인 필요')
            elif (origin is None or origin['turn'] != turn or origin['kind'] not in ('confirmed_hit','klukai_drift_primary') or
                    origin['hit']['attacker_id'] == u or origin['hit']['attack_type'] != 'area' or
                    (origin.get('drift_parent_skill_id',origin['hit']['selection']['skill_id']) not in AREA and (e.get('reviewed_source_area') is not True or origin.get('source_skill_category') is None)) or origin['hit']['target_id'] != h['target_id']):
                raise ValueError('페리티아 지원: 확인된 다른 아군의 범위 타격 및 동일 대상 필요')
            if (not turn or u not in peritya_state or u not in resources.initial or
                    support_key in used_support or not _bool(e['in_range']) or h['element'] != 'physical'):
                raise ValueError('페리티아 지원: 고유 원인 및 사거리 필요')
            if 'reviewed_source_area' in e and e['reviewed_source_area'] is not True:
                raise ValueError('추가 범위 원인 확인 필요')
            leap = 921021 in resources.initial[u]['key_ids']
            if leap != ('leap_hit' in e):
                raise ValueError('도약키 장착과 도약 지원 입력 일치 필요')
            moved = _bool(e['moved_before'])
            movement = _int(e['remaining_movement'],0,64,'잔여 이동력')
            rank = roster[u]['rank']
            state = peritya_state[u]
            bonus = min(movement,3)*10
            guardian_bonus = 0
            if 'mechty_guardian_source' in e:
                source = _int(e['mechty_guardian_source'],1,1000000,'꿈속 수호자 제공자')
                if source not in guardian_cast_turns or not 0 <= turn-guardian_cast_turns[source] < MECHTY_BUFF_RULES[105107][1]:
                    raise ValueError('유효한 꿈속 수호자 밤 시전 필요')
                guardian_bonus = MECHTY_BUFF_RULES[1051072][3]//10
            normal_sid = nominal_support_skill(rank,False,1)
            receipt = special(h,u,normal_sid,500,bonus+guardian_bonus,'nominal_peritya_support',{}, {})
            sid = nominal_support_skill(rank,leap,state['used']+1)
            gain = nominal_support_gain(rank,moved)
            if leap:
                leap_gain = _int(e['leap_gain'],0,64,'도약 지원 명시 지수')
                leap_bonus = _int(e['leap_movement_bonus_percent'],0,bonus,'도약 지원 명시 이동 피해 증가')
                variant = e['leap_hit']
                variant_sid = nominal_support_skill(rank,True,3)
                support_variants[n] = (normal_sid,variant_sid)
                variant_receipt = special(variant,u,variant_sid,500,leap_bonus+guardian_bonus,'nominal_peritya_leap_support',{}, {},attack_type='area')
                if variant['element']!='acid' or any(variant[k]!=h[k] for k in ('target_id','target_base_defense','cover_multiplier','panel')):
                    raise ValueError('도약 지원의 동일 대상/패널과 산성 피해 필요')
                if sid==variant_sid:
                    h,receipt = variant,variant_receipt
                    bonus,gain = leap_bonus,leap_gain
            if not grenade_source:
                used_support.add(support_key)
            if u in survival.allies and survival.allies[u]['hp']==0:
                raise ValueError('사망 페리티아 지원 미지원')
            target = _int(h['target_id'],1,1000000,'지원 대상')
            if not grenade_positive or origin is None or state['used'] >= state['limit'] or (target in enemy.states and enemy.states[target]['hp']==0):
                reason = 'grenade_nonpositive' if not grenade_positive else 'recast_unavailable' if origin is None else 'support_limit' if state['used']>=state['limit'] else 'target_dead'
                info.update(unit_id=u,trigger_hit=trigger_id,skipped=reason)
                skipped_optional_hits[n]=(u,turn)
                trace.append(info)
                continue
            state['used'] += 1
            provenance = dict(trigger_hit=trigger_id,support_index=state['used'],limit=state['limit'],nominal_gain=gain,remaining_movement=movement,moved_before=moved,nominal_movement_bonus_percent=bonus,skill_id=sid,leap=leap,enhanced=sid!=normal_sid)
            if guardian_bonus:
                provenance.update(mechty_guardian_source=source,mechty_guardian_bonus_percent=guardian_bonus,
                                  mechty_guardian_remaining=MECHTY_BUFF_RULES[105107][1]-(turn-guardian_cast_turns[source]),
                                  actual_guardian_activation_confirmed=False)
            if recast_source:
                provenance['reviewed_recast_source'] = True
            if grenade_source:
                provenance['reviewed_grenade_index'] = idx
            receipt['provenance'] = provenance
            append_hit(h,n,kind,receipt)
            info.update(unit_id=u,receipt=provenance,resource_gain=resources.apply(dict(event='team_resource_event',occurrence=n,unit_id=u,receipt=dict(event='confirmed_external_gain',points=gain)),turn,hit_ids,survival,stability,enemy,buffs) if gain else None)
        elif kind in ('qiongjiu_ultimate', 'qiongjiu_support', 'qiongjiu_support_if_available'):
            if not turn:
                raise ValueError('확인된 턴 시작 필요')
            u = _int(e.get('unit_id'), 1, 1000000, '경구 ID')
            if u not in q:
                raise ValueError('경구 대상 필요')
            if kind == 'qiongjiu_ultimate':
                if u in survival.allies and survival.allies[u]['hp'] == 0:
                    raise ValueError('관측된 사망 인형의 결전기 미지원')
                _shape(e, ('event', 'occurrence', 'unit_id', 'skill_id', 'full_potential'))
                q[u].append(dict(event='confirmed_ultimate', occurrence=n, skill_id=e['skill_id'], full_potential=e['full_potential']))
            else:
                _shape(e, ('event', 'occurrence', 'unit_id', 'trigger_hit', 'in_range', 'hit'))
                trigger_id = _int(e['trigger_hit'], 1, n-1, '지원 공격 원인')
                trigger = hit_ids.get(trigger_id)
                validate_hit_shape(e['hit'])
                if (trigger is None or trigger['turn'] != turn or trigger['kind'] in ('qiongjiu_support', 'qiongjiu_support_if_available', ROSTER_SUPPORT_EVENT) or
                        trigger['hit']['attacker_id'] == u or trigger['hit']['attack_type'] != 'single' or
                        trigger['hit']['target_id'] != e['hit']['target_id'] or (u, trigger_id) in used_support):
                    raise ValueError('동일 턴의 다른 아군 단일 피해와 동일 적 대상 필요; 중복·연쇄 지원 미지원')
                used_support.add((u, trigger_id))
                if kind == 'qiongjiu_support_if_available':
                    from .sentinel_qiongjiu import SUPPORT_REPLAY
                    # Only the documented count gate is automatic. Range and
                    # triggering damage are still explicit scenario inputs.
                    if not _bool(e['in_range']):
                        raise ValueError('지원 공격 사거리 확인 필요')
                    special(e['hit'], u, SUPPORT_REPLAY['attack_skill_id'], SUPPORT_REPLAY['coefficient'],
                            0, 'confirmed_support_receipt', {}, {})
                    if u in survival.allies and survival.allies[u]['hp'] == 0:
                        raise ValueError('관측된 사망 인형의 지원 공격 미지원')
                    target = _int(e['hit']['target_id'],1,1000000,'지원 대상')
                    if target in enemy.states and enemy.states[target]['hp']==0:
                        info.update(unit_id=u,trigger_hit=trigger_id,skipped='target_dead',remaining=q_state[u]['limit']-q_state[u]['used'])
                        skipped_optional_hits[n] = (u,turn)
                        trace.append(info)
                        continue
                    if q_state[u]['used'] >= q_state[u]['limit']:
                        info.update(unit_id=u, trigger_hit=trigger_id, skipped='support_limit', remaining=0)
                        skipped_optional_hits[n] = (u,turn)
                        trace.append(info)
                        continue
                q[u].append(dict(event='confirmed_support_attack', occurrence=n, ally_single_damage=True, in_range=e['in_range']))
            q_state[u] = mechanic(u, 'support_replay', q[u], q_state[u])
            receipt = q_state[u]['events'][-1]
            if kind != 'qiongjiu_ultimate':
                provenance = dict(receipt, trigger_hit=trigger_id, passive_skill_id=q_state[u]['passive_skill_id'])
                h = e['hit']
                append_hit(h, n, kind, special(h, u, receipt['attack_skill_id'], receipt['raw_coefficient'], 0,
                                             'confirmed_support_receipt', provenance, {}))
            info.update(unit_id=u, receipt=receipt)
        elif kind in ('tololo_battle_start', 'tololo_action_start', 'tololo_water_stack', 'tololo_attack'):
            u = _int(e.get('unit_id'), 1, 1000000, '토로로 ID')
            if u not in t:
                raise ValueError('토로로 대상 필요')
            if kind == 'tololo_battle_start':
                _shape(e, ('event', 'occurrence', 'unit_id'))
                if turn:
                    raise ValueError('전투 시작은 첫 턴 전에만 가능')
                sub = dict(event='confirmed_battle_start', occurrence=n)
            elif kind == 'tololo_action_start':
                _shape(e, ('event', 'occurrence', 'unit_id', 'extra_action'))
                if not turn or u in open_action:
                    raise ValueError('턴 시작 및 이전 행동 종료 확인 필요')
                sub = dict(event='confirmed_action_start', occurrence=n, extra_action=e['extra_action'])
                open_action.add(u)
            elif kind == 'tololo_water_stack':
                _shape(e, ('event', 'occurrence', 'unit_id', 'trigger_hit'))
                trigger_id = _int(e['trigger_hit'], 1, n-1, '탁류 피해 원인')
                trigger = hit_ids.get(trigger_id) or external_water.get(trigger_id)
                if (trigger is None or trigger['turn'] != turn or trigger['hit']['attacker_id'] == u or
                        trigger['hit']['element'] != 'water' or (u, trigger_id) in used_water):
                    raise ValueError('동일 턴의 다른 아군 탁류 피해 확인 필요; 중복 금지')
                used_water.add((u, trigger_id))
                sub = dict(event='confirmed_ally_water_damage', occurrence=n)
                info['trigger_hit'] = trigger_id
            else:
                _shape(e, ('event', 'occurrence', 'unit_id', 'hit', 'own_buff_count', 'weakness_hit', 'target_killed', 'other_confirmed_gain'))
                if u not in open_action:
                    raise ValueError('확인된 행동 시작 필요')
                h = e['hit']
                validate_hit_shape(h)
                _shape(h['selection'], ('rank', 'skill_id'))
                sid = h['selection']['skill_id']
                sub = dict(event='confirmed_attack_end', occurrence=n, skill_id=sid,
                           **{k:e[k] for k in ('own_buff_count', 'weakness_hit', 'target_killed', 'other_confirmed_gain')})
                if _bool(e['weakness_hit']) != (_int(h['weakness_count'], 0, 2, '약점 수') > 0):
                    raise ValueError('약점 명중 확인과 피해 입력 불일치')
                open_action.remove(u)
            previous = t_state[u]
            t[u].append(sub)
            t_state[u] = mechanic(u, 'potential_replay', t[u], previous)
            receipt = t_state[u]['events'][-1]
            cooldown = advance_cooldowns(previous,t_state[u],sub if kind=='tololo_attack' else None)
            if cooldown is not None:
                info['cooldown_receipt'] = cooldown
            if kind == 'tololo_attack':
                if receipt['raw_coefficient'] is None or receipt['skill_displayed_element'] != h['element']:
                    raise ValueError('토로로 검토된 기본 단일 타격만 지원')
                # Confirmed passive stack state immediately before this attack.
                from .sentinel_tololo import POTENTIAL_REPLAY
                rate = Decimal(POTENTIAL_REPLAY['crit_per_stack_permille'][roster[u]['rank']] * previous['stacks'])/10
                provenance = dict(receipt, passive_skill_id=t_state[u]['passive_skill_id'], pre_hit_stacks=previous['stacks'], pre_hit_crit_bonus_pp=rate)
                append_hit(h, n, kind, special(h, u, sid, receipt['raw_coefficient'], receipt['skill_displayed_damage_bonus_percent'] or 0,
                                             'confirmed_potential_receipt', provenance,
                                             dict(crit_rate_bonus_pp=rate, crit_damage_bonus_pp=rate)))
            info.update(unit_id=u, receipt=receipt)
            if kind == 'tololo_attack':
                enemy.attacks[n]['declared_killed'] = e['target_killed']
                if overflow and (u in overflow['multi'] if 'multi' in overflow else u==overflow['recipient']):
                    heal = sf.overflow_after_attack(overflow['multi'][u] if 'multi' in overflow else overflow,turn,n)
                    if heal is not None:
                        info['nominal_overflow_heal'] = heal
                info['other_confirmed_gain'] = e['other_confirmed_gain']
        else:
            raise ValueError('검토되지 않은 제대 순서 이벤트')
        if FOLLOWUP_STATE_FIELD in e:
            if kind in ('peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed', TYPED_EVENT, EXTRA_ATTACK_EVENT, COUNTER_EVENT, AMBUSH_EVENT):
                attack = callbacks.receipts[-1]
            elif kind == 'summon_attack_observed':
                attack = summons.attacks[-1]
            else:
                raise ValueError('실제 후속 공격 상태 관측 필요')
            receipt = apply_followup_state(e, attack, stability, resources, turn, summon=kind == 'summon_attack_observed')
            attack['followup_state_receipt'] = receipt
            info['followup_state_receipt'] = receipt
            if kind in (COUNTER_EVENT, AMBUSH_EVENT):
                comparison = compare_counter_stability(receipt['stability'])
                attack['stability_comparison'] = comparison
                info['stability_comparison'] = comparison
        trace.append(info)
        if resource_clock is not None:
            resource_clock.observe(n,turn,kind,resources.states,t_state,q_state)
    if _capture is not None:
        # Finalization mutates trace and callback receipts. Keep a detached
        # pre-finalization checkpoint; the caller publishes it only on success.
        _capture(clone_checkpoint((
            buff_checkpoint, roster, survival, enemy, mirages, summons, stability, resources, keys, equipment,
            dynamic_remolding, phenomena, q, t, initial, q_state, t_state, resource_clock, maki_pending,
            klukai_casts, klukai_counter, klukai_counter_sources, klukai_counter_events, acid_states, acid_events,
            acid_hit_snapshots, acid_ticks, toxic_events, toxic_bursts, toxic_cast_ids, acid_action, springfield_info, talis, overflow,
            drift_primary_casts, roster_recast_sources, vector_fixed, unmodeled_lainie_hits,
            unmodeled_persona_hits, daiyan_streams, daiyan_states, open_action, used_support, guardian_cast_turns,
            sleepwalking, sleepwalking_events, sleepwalking_hit_bonuses, rank6_passive_source, rank6_passive_hits,
            grenade_events, grenade_pending, sleepwalking_night_pending, grenade_support_sources,
            grenade_support_cursor, grenade_support_window, peritya_state, used_water, skipped_optional_hits,
            optional_observations, support_variants, variant_observations, buffs, hits, hit_ids, resolved, trace,
            turn, latest_buff, direct_grants, manual_cast_buffs, extra_effects, chain_actions, buff_replay_length,
            current_buff_replay, action_reviews, ally_ice_proofs, makiatto_direct_proofs, callbacks
        ), {id(callback_effect_resolver): None, id(buff_checkpoint.source): None,
            id(buff_checkpoint.variant): None}))
    if grenade_pending:
        raise ValueError('몽유 유탄 행동 종료 누락')
    if grenade_events and enemy.states:
        raise ValueError('몽유 유탄 연구는 적 HP 원장 병용 미지원')
    if acid_action is not None:
        raise ValueError('강산 행동 종료 필요')
    buff_replay = validated_buff_replay()
    buff_steps = {step['occurrence']:step['changes'] for step in buff_replay['history']}
    for step in trace:
        if step['occurrence'] in buff_steps:
            step['buff_changes'] = buff_steps[step['occurrence']]
    result = _compare_team_buff_damage(revision=revision, members=members, model=MODEL,
                                       events=buffs, hits=hits, resolved=resolved,
                                       _validated_buff_replay=buff_replay,
                                       key_receipts=keys.damage_receipts(hit_ids),
                                       ally_key_receipts=keys.ally_damage_receipts(hit_ids),
                                       equipment_receipts=equipment.damage_receipts(hit_ids),
                                       phenomenon_receipts=phenomena.damage_receipts(hit_ids),
                                       ally_ice_proofs=ally_ice_proofs, makiatto_direct_proofs=makiatto_direct_proofs,
                                       reference_seen=callbacks.reference_seen,
                                       allow_empty=bool(buffs or action_reviews or q_state or t_state or enemy.states or survival.allies or survival.lainie or stability.states or resources.states or keys.loadouts or equipment.loadouts or phenomena.loadouts or summons.instances or callbacks.receipts or extra_effects.receipts or mirages.states))
    for n, info in hit_ids.items():
        row = result['hits'][info['index']]
        row.update(sequence_occurrence=n, sequence_kind=info['kind'], turn=info['turn'])
        if n in rank6_passive_hits:
            row['nominal_mechty_rank6_passive'] = rank6_passive_hits[n]
        if n in sleepwalking_hit_bonuses:
            row['nominal_mechty_sleepwalking'] = sleepwalking_hit_bonuses[n]
        if n in acid_hit_snapshots:
            row['nominal_acid_defense'] = acid_hit_snapshots[n]
        if 'springfield_false_info_projection' in info:
            row['nominal_springfield_false_info'] = info['springfield_false_info_projection']
        if 'springfield_overflow_projection' in info:
            row['nominal_springfield_overflow'] = info['springfield_overflow_projection']
        if 'springfield_talis_water_projection' in info:
            row['nominal_springfield_talis_water'] = info['springfield_talis_water_projection']
    if springfield_info:
        u = springfield_info['source_unit_id']
        target = springfield_info['target_id']
        if keys.loadouts.get(u,{}).get('key_ids') or target in stability.states or target in enemy.states:
            raise ValueError('거짓 정보 고정 적/키 가설 불일치')
        if any(result['hits'][hit_ids[n]['index']]['after']['expected_damage'] <= 0 for n in springfield_info['grants']):
            raise ValueError('거짓 정보 원인 타격 양의 모델 피해 필요')
    if overflow.get('pending') is not None:
        raise ValueError('다인 회복 대상 선택 누락')
    if overflow and (enemy.states or stability.states or survival.allies or any(v.get('key_ids') for v in keys.loadouts.values()) or equipment.loadouts or phenomena.loadouts or summons.instances):
        raise ValueError('넘치는 보살핌 정적 체력/장비 미포함 연구 가설 불일치')
    if talis:
        if (enemy.states or stability.states or survival.allies or keys.loadouts.get(talis['source'],{}).get('key_ids') or
                equipment.loadouts or phenomena.loadouts or summons.instances):
            raise ValueError('타리스 정적 체력/장비 미포함 연구 가설 불일치')
    for burst in toxic_bursts:
        if result['hits'][hit_ids[burst['occurrence']]['index']]['after']['expected_damage'] <= 0:
            raise ValueError('독성 시전 원인 타격의 모델 피해가 양수가 아님')
    # A support/stack trigger must also have a positive modeled HP component;
    # that is not evidence of an actual in-game hit, which the caller confirms.
    for _, trigger_id in used_support | used_water | callbacks.causes:
        if trigger_id in roster_recast_sources and trigger_id in skipped_optional_hits:
            continue
        if trigger_id in external_water and (trigger_id not in hit_ids):
            continue
        if result['hits'][hit_ids[trigger_id]['index']]['after']['expected_damage'] <= 0:
            raise ValueError('원인 타격의 모델 피해가 양수가 아님')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal_fixed_total = sum((r['nominal_fixed_total'] for r in vector_fixed), Decimal(0))
    formula_result = mirages.result(enemy)
    if unmodeled_lainie_hits or unmodeled_persona_hits:
        observed = {r['trigger_hit']: r for r in enemy.receipts if 'derived_damage_overflow' in r}
        if any(n not in observed for n in (*unmodeled_lainie_hits, *unmodeled_persona_hits)):
            raise ValueError('레이니 관측 타격의 상한 전 피해 및 체력/보호막 감소 관측 필요')
    if unmodeled_lainie_hits:
        formula_result['unmodeled_lainie_hit_occurrences'] = unmodeled_lainie_hits
    if unmodeled_persona_hits:
        formula_result['unmodeled_persona_hit_occurrences'] = unmodeled_persona_hits
    from .compound_damage_research import compare_observation
    counter_comparisons = []
    observed_by_hit = {r['trigger_hit']: r for r in enemy.receipts if 'derived_damage_overflow' in r}
    ally_ice_comparisons = []
    makiatto_direct_comparisons = []
    for n, info in hit_ids.items():
        row = result['hits'][info['index']]
        if 'makiatto_direct_projection' in row:
            if n not in observed_by_hit:
                raise ValueError('마키아토 직접 효과의 상한 전 피해 관측 필요')
            comparison = compare_ally_ice_observation(row['makiatto_direct_projection'], observed_by_hit[n])
            if row['makiatto_direct_projection']['observed_chain_stacks_after'] is not None:
                comparison['chain_stack_comparison'] = compare_chain_stack(row['makiatto_direct_projection'], observed_by_hit[n])
            row['makiatto_direct_comparison'] = comparison
            makiatto_direct_comparisons.append(comparison)
        if 'alva_ally_ice_projection' not in row:
            continue
        if n not in observed_by_hit:
            raise ValueError('앨바 아군 빙결 타격의 상한 전 피해 관측 필요')
        projection = row['alva_ally_ice_projection']
        comparison = compare_ally_ice_observation(projection, observed_by_hit[n])
        row['alva_ally_ice_comparison'] = comparison
        ally_ice_comparisons.append(comparison)
    ambush_comparisons = []
    for ambush in callbacks.receipts:
        if not ambush.get('makiatto_ambush'):
            continue
        n = ambush['occurrence']
        if n not in observed_by_hit:
            raise ValueError('매복의 상한 전 피해 및 실제 적용 피해 관측 필요')
        if 'alva_ally_ice_projection' in ambush:
            comparison = compare_ally_ice_observation(ambush['alva_ally_ice_projection'],observed_by_hit[n])
            ambush['alva_ally_ice_comparison'] = comparison
            ally_ice_comparisons.append(comparison)
        elif 'research_damage' in ambush:
            comparison = compare_observation(ambush['research_damage'],observed_by_hit[n])
        else:
            continue
        if 'makiatto_effect_proof' in ambush:
            critical = ambush['makiatto_effect_proof']['critical_observed']
            comparison['critical_observed'] = critical
            comparison['exact_observed_minus_confirmed_hit'] = (None if critical is None else
                comparison['exact_observed_minus_critical' if critical else 'exact_observed_minus_normal'])
        ambush['research_comparison'] = comparison
        ambush_comparisons.append(comparison)
    if ambush_comparisons:
        formula_result['makiatto_ambush_damage_comparisons'] = ambush_comparisons
    if makiatto_direct_comparisons:
        formula_result['makiatto_direct_comparisons'] = makiatto_direct_comparisons
    if ally_ice_comparisons:
        formula_result['alva_ally_ice_comparisons'] = ally_ice_comparisons
    for counter in callbacks.receipts:
        if not counter.get('alva_counter'):
            continue
        if counter['occurrence'] not in observed_by_hit:
            raise ValueError('앨바 반격의 상한 전 피해 및 적용 피해 관측 필요')
        if 'research_damage' in counter:
            comparison = compare_observation(counter['research_damage'], observed_by_hit[counter['occurrence']])
            if 'ice_effect_projection' in counter:
                comparison['ice_effect_projection'] = counter['ice_effect_projection']
                comparison['before_effect_comparison'] = compare_observation(
                    counter['ice_effect_projection']['before'], observed_by_hit[counter['occurrence']])
            counter['research_comparison'] = comparison
            counter_comparisons.append(comparison)
    if counter_comparisons:
        formula_result['alva_counter_damage_comparisons'] = counter_comparisons
    research_comparisons = []
    for item in trace:
        component = item.get('compound_component', item.get('persona_component', item.get('mirage_detail', {})))
        if 'research_damage' in component:
            receipt = next(r for r in enemy.receipts if r['trigger_hit'] == item['occurrence'])
            research_comparisons.append(compare_observation(component['research_damage'], receipt))
    if research_comparisons:
        formula_result['compound_damage_comparisons'] = research_comparisons
    if formula_observations is not None:
        from .formula_ledger import _calculate_from_replay
        _shape(formula_observations, ('initial_units','queries','confirmed'))
        formula_result['formula_ledger'] = _calculate_from_replay(
            revision=revision,members=members,replay=buff_replay,
            timeline=[e['occurrence'] for e in events],validated_hits=hits,
            shield_transitions=survival.shield_instances.transitions,**formula_observations)
    if record_observations is not None:
        from .record_formulas import calculate_record_queries
        _shape(record_observations, ('observations','queries','confirmed') +
               tuple(k for k in ('transitions', 'heal_overflow_links', 'hit_record_links', 'named_transitions') if isinstance(record_observations, dict) and k in record_observations))
        formula_result['record_formula_ledger'] = calculate_record_queries(
            revision=revision,members=members,timeline=[e['occurrence'] for e in events],replay_trace=trace,**record_observations)
    # Every observed release must be paired with its exact target-local reset.
    releases = {r['occurrence'] for r in trace if r.get('skill_id') == NAMED_RECORD_RESET[0]
                and r['event'] in ('lainie_hit_observed', 'summon_attack_observed')}
    linked = {r['trigger_hit'] for r in formula_result.get('record_formula_ledger', {}).get('named_record_ledger', {}).get('transitions', [])
              if 'trigger_hit' in r}
    if releases != linked:
        raise ValueError('누적 피해 공격과 초기화 관측의 일대일 연결 필요')
    observed_summary = observed_damage_summary(summons.attacks, callbacks.receipts, result['expected_total']['after'])
    if unmodeled_lainie_hits or mirages.hit_occurrences:
        observed_summary['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] = None
    if resource_clock is not None:
        formula_result['observed_resource_clock'] = resource_clock.result()
    with localcontext() as ctx:
        ctx.prec = 256
        grenade_after = sum((r['assumed_damage'] for r in grenade_events), Decimal(0))
        grenade_before = sum((r.get('before_damage',r['assumed_damage']) for r in grenade_events), Decimal(0))
        toxic_after = sum((r['assumed_damage'] for r in toxic_bursts), Decimal(0))
        toxic_before = sum((r.get('before_damage',r['assumed_damage']) for r in toxic_bursts), Decimal(0))
    return dict(result, **formula_result, **summons.result(), **callbacks.result(),
                **({"springfield_false_info_research":dict(source_unit_id=springfield_info["source_unit_id"],target_id=springfield_info["target_id"],rate=springfield_info["rate"],remaining_turns=max(0,springfield_info["expires_before_turn"]-turn),grant_occurrences=springfield_info["grants"],actual_application_confirmed=False)} if springfield_info else {}),
                **({'springfield_talis_research':dict(source_unit_id=talis['source'],target_id=talis['target'],remaining_turns=max(0,talis['expiry']-turn),
                    turn_support_count=talis['used'] if talis['turn']==turn else 0,cast_occurrences=talis['casts'],support_occurrences=talis['supports'],actual_application_confirmed=False)} if talis else {}),
                **({'springfield_talis_water_research':dict(
                    stack_count=talis['water_stacks'] if turn<talis['water_expiry'] else 0,
                    stack_remaining_turns=max(0,talis['water_expiry']-turn), actual_application_confirmed=False)}
                    if talis and sf.WATER_FIELD in talis['config'] else {}),
                **({"springfield_overflow_research":sf.multi_summary(overflow,turn) if 'multi' in overflow else sf.overflow_summary(overflow,turn)} if overflow else {}),
                **({"springfield_friendship_research":sf.multi_friendship_summary(overflow,turn) if 'multi' in overflow else sf.friendship_summary(overflow,turn)} if "friendship" in overflow else {}),
                **observed_summary,
                predicted_status_damage_summary=predicted_status_damage_summary(callbacks.predictions), **survival.result(), **enemy.result(), **stability.result(), **resources.result(), **dynamic_remolding.result(), **phenomena.result(), model=model, trace=trace, team_active_buffs=buff_replay['recipients'], team_key_loadouts=keys.loadouts, team_equipment_loadouts=equipment.loadouts, team_equipment_states=equipment.states, qiongjiu_states=q_state, peritya_support_states=peritya_state, tololo_states=t_state,
                chain_transition_observations=[dict(reference=r['chain_effect_reference'], **{k:r[k] for k in ('chain_damage_change','chain_heal_change','chain_cooldown_change','chain_stability_change') if k in r})
                    for r in trace if any(k in r for k in ('chain_damage_change','chain_heal_change','chain_cooldown_change','chain_stability_change'))],
                **chain_actions.result(),
                extra_slot_effect_receipts=extra_effects.receipts,
                team_action_reviews=action_reviews, open_action_ids=sorted(open_action), makiatto_pending_first_hits=dict(maki_pending),
                klukai_recast_states={u:dict(cast_occurrence=c['occurrence'], receipt=c['receipt'],
                                            targets=sorted(c['targets']), closed=c['closed'], recast_used=bool(c['targets']),
                                            recast_available=c['receipt']['recast_available'] and not c['targets'] and not c['closed']) for u,c in klukai_casts.items()},
                klukai_nominal_counter_states=klukai_counter, klukai_nominal_counter_events=klukai_counter_events,
                klukai_nominal_acid_states=acid_states, klukai_nominal_acid_events=acid_events,
                klukai_nominal_toxic_events=toxic_events, klukai_nominal_toxic_bursts=toxic_bursts,
                nominal_toxic_burst_total=toxic_after, nominal_toxic_burst_before_total=toxic_before,
                mechty_nominal_sleepwalking_states=sleepwalking, mechty_nominal_sleepwalking_events=sleepwalking_events,
                mechty_nominal_grenade_events=grenade_events, nominal_mechty_grenade_total=grenade_after,
                nominal_mechty_grenade_before_total=grenade_before,
                klukai_nominal_acid_ticks=acid_ticks, nominal_acid_tick_total=sum(r['assumed_damage'] for r in acid_ticks),
                vector_nominal_fixed_receipts=vector_fixed,
                vector_nominal_fixed_total=nominal_fixed_total, daiyan_states=daiyan_states,
                scope='Confirmed partial sequence only. Optional nominal Klukai counter uses a positive-hit single-enemy hypothesis adjusts cooldown, not normal points; optional isolated strong acid hypothesis adjusts the defense operand on both sides; opt-in inter-turn nominal ticks, optional isolated toxic duration and grant after tick before duration decrement, optional rank-six single-target global activation after action grants without duration step, opt-in toxic cast and explicit final or provisional shared-panel forced burst, and sleepwalking grenades (explicit final damage or provisional shared-panel formula; opt-in grenade support/counter hypotheses) are recorded separately from direct expected totals. Before/after retain the same intrinsic rules and exclude/include selected active buffs; conditional critical branches use each side’s first-hit probability. Summon and callback nominal attacks, Vector nominal fixed and Klukai parent damage are not included in expected totals. Conditional status-support forecasts are separate and never observed or ranked; no inferred status applications, support chains, full turns, automatic targeting, damage rounding proof or optimizer scoring. Other effects/panel exclude replayed intrinsic bonuses, selected buff scalars and confirmed key effects. Keys, explicitly confirmed equipment and phenomenon effects are held constant on both sides; unmodeled and auxiliary effects, including nominal dynamic remolding receipts, remain outside damage.')
