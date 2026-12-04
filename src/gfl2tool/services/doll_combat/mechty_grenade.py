"""Explicit conditional sleepwalking grenade sequence; not observed runtime routing."""
from .receipts import _shape, _int
from ..combat_formula_research import _number
from ..combat_scenarios import _EFFECTS
from .acid_schedule_vitals import LIMIT
from .acid_matrix_ultimate_area import position_areas, footprint_distance
from .acid_matrix_death_chain import _chain, grenade_death_snapshot
from .peritya_support import nominal_support_skill
from .acid_terrain import instability_stability
from .mechty_area import acid_tile_cast, acid_tile_receipt, acid_tile_weakness_targets
from .mechty_grenade_formula import (configure_formula, configure_formula_bonus, enhanced_formula,
                                    FORMULA_MODE, EXPLICIT_MODE, resolve_formula_hit, apply_strong_acid_defense, apply_night_damage_buffs,
                                    configure_support_formula, apply_support_guardian, apply_support_movement,
                                    apply_support_debuff, apply_support_enemy_defense, apply_grenade_vulnerability, apply_grenade_terrain_weakness)


def configure_grenades(raw, geometry, rank):
    formula = isinstance(raw, dict) and 'formula_by_target' in raw
    _shape(raw, ('first_kind','area_skill_id','basic_skill_id', 'formula_by_target' if formula else 'damage_by_target',
                 'assume_reset_alternation_each_action','assume_nearest_live_each_shot',
                 'assume_manhattan_radius_three','assume_explicit_final_damage',
                 'assume_omit_extra_support_and_resource_effects','assume_omit_secondary_skill_effects')+ tuple(k for k in ('extra_effects','secondary_effects','carry_alternation','basic_resource','basic_bonus','intra_grenade_acid') if k in raw))
    if not geometry or any(v is not True for k,v in raw.items() if k.startswith('assume_') and k not in ('assume_omit_extra_support_and_resource_effects','assume_omit_secondary_skill_effects','assume_reset_alternation_each_action','assume_explicit_final_damage')) or raw['assume_omit_extra_support_and_resource_effects'] is not ('extra_effects' not in raw):
        raise ValueError('잠꼬대 유탄 좌표/연구 가정 필요')
    if raw['assume_explicit_final_damage'] is not (not formula):
        raise ValueError('유탄 공식/명시 피해 설정 불일치')
    if raw['assume_omit_secondary_skill_effects'] is not ('secondary_effects' not in raw):
        raise ValueError('유탄 부가 효과 생략/설정 불일치')
    carry = 'carry_alternation' in raw
    if raw['assume_reset_alternation_each_action'] is not (not carry):
        raise ValueError('유탄 교대 초기화/이월 설정 불일치')
    if carry:
        _shape(raw['carry_alternation'], ('assume_continue_across_actions_and_turns',))
        if raw['carry_alternation']['assume_continue_across_actions_and_turns'] is not True:
            raise ValueError('유탄 교대 이월 연구 가정 필요')
    resource = 'basic_resource' in raw
    if resource:
        _shape(raw['basic_resource'], ('assume_basic_grenade_cast_while_dream_active','assume_gain_after_action'))
        if any(v is not True for v in raw['basic_resource'].values()):
            raise ValueError('유탄 지수 연구 가정 필요')
    expected_area, expected_basic = (1051090811,1051090813) if rank<4 else (1051090851,1051090853)
    if raw['first_kind'] not in ('area','basic') or (raw['area_skill_id'],raw['basic_skill_id'])!=(expected_area,expected_basic):
        raise ValueError('잠꼬대 유탄 실행 후보/교대 설정 오류')
    formula_receipts = bonus_receipts = None
    if formula:
        damage, formula_receipts = configure_formula(raw['formula_by_target'], geometry['target_tiles'])
    else:
        rows=raw['damage_by_target']
        if type(rows) is not list or len(rows)!=len(geometry['target_tiles']):
            raise ValueError('잠꼬대 유탄 전체 대상 피해 필요')
        damage={}
        for row in rows:
            _shape(row, ('target_id','area_unbroken','area_broken','basic_unbroken','basic_broken'))
            tid=_int(row['target_id'],1,1000000,'유탄 대상')
            if tid not in geometry['target_tiles'] or tid in damage:
                raise ValueError('잠꼬대 유탄 대상 중복/미등록')
            damage[tid]={k:_int(row[k],0,LIMIT,'유탄 명시 피해') for k in row if k!='target_id'}
    bonus = None
    if 'basic_bonus' in raw and formula:
        if rank < 4:
            raise ValueError('유탄 일반공격 강화 4돌 필요')
        configure_formula_bonus(raw['basic_bonus'])
        bonus, bonus_receipts = enhanced_formula(formula_receipts)
    elif 'basic_bonus' in raw:
        spec = raw['basic_bonus']
        _shape(spec, ('enhanced_damage_by_target','assume_area_grants_while_dream_active',
                      'assume_basic_consumes_on_cast','assume_refresh_through_next_turn',
                      'assume_separate_explicit_final_damage'))
        if rank < 4 or any(v is not True for k,v in spec.items() if k.startswith('assume_')):
            raise ValueError('유탄 일반공격 강화 4돌/연구 가정 필요')
        rows = spec['enhanced_damage_by_target']
        if type(rows) is not list or len(rows) != len(damage):
            raise ValueError('강화 유탄 전체 대상 피해 필요')
        bonus = {}
        for row in rows:
            _shape(row, ('target_id','basic_unbroken','basic_broken'))
            tid = _int(row['target_id'],1,1000000,'강화 유탄 대상')
            if tid not in damage or tid in bonus:
                raise ValueError('강화 유탄 대상 중복/미등록')
            bonus[tid] = {k:_int(row[k],0,LIMIT,'강화 유탄 명시 피해') for k in row if k!='target_id'}
    extra = support_formula = None
    support_acid = support_guardian = support_movement = support_debuff = support_enemy_defense = support_mechty_keys = False
    if 'extra_effects' in raw:
        spec = raw['extra_effects']
        formula_support = 'support_formula_by_target' in spec
        _shape(spec, ('support_formula_by_target' if formula_support else 'support_damage_by_target',
                      'assume_area_only_one_support','assume_support_before_death_chain','assume_acid_resource_once_per_positive_occurrence',
                      'assume_existing_acid_ledger_at_action_end','assume_explicit_final_support_damage'))
        if spec['assume_explicit_final_support_damage'] is not (not formula_support) or any(
                v is not True for k,v in spec.items() if k.startswith('assume_') and k!='assume_explicit_final_support_damage'):
            raise ValueError('유탄 추가 지원/자원 연구 가정 필요')
        if formula_support:
            model=spec['support_formula_by_target']
            support_formula=configure_support_formula(model, damage)
            support_acid='strong_acid_defense' in model
            support_guardian='guardian' in model
            support_movement='movement' in model
            support_debuff='debuff' in model
            support_mechty_keys=bool(model.get('debuff',{}).get('assume_other_counts_exclude_mechty_keys'))
            support_enemy_defense='enemy_buff_defense' in model
            extra={tid:{k:v['damage'] for k,v in row.items()} for tid,row in support_formula.items()}
        else:
            rows=spec['support_damage_by_target']
            if type(rows) is not list or len(rows)!=len(damage):
                raise ValueError('유탄 지원 전체 대상 피해 필요')
            extra={}
            for row in rows:
                _shape(row, ('target_id','normal_unbroken','normal_broken','leap_unbroken','leap_broken'))
                tid=_int(row['target_id'],1,1000000,'유탄 지원 대상')
                if tid not in damage or tid in extra:
                    raise ValueError('유탄 지원 대상 중복/미등록')
                extra[tid]={k:_int(row[k],0,LIMIT,'유탄 지원 명시 피해') for k in row if k!='target_id'}
    secondary = {}
    if 'secondary_effects' in raw:
        spec = raw['secondary_effects']
        _shape(spec, tuple(k for k in ('fixed_damage','acid_tiles') if isinstance(spec,dict) and k in spec))
        if not spec:
            raise ValueError('유탄 부가 효과 선택 필요')
        if 'fixed_damage' in spec:
            fixed = spec['fixed_damage']
            _shape(fixed, ('effective_attack','assume_area_after_direct_before_support','assume_floor_half_attack_no_extra_triggers'))
            if rank < 4 or any(v is not True for k,v in fixed.items() if k.startswith('assume_')):
                raise ValueError('유탄 고정 피해 4돌/연구 가정 필요')
            secondary['fixed_attack'] = _int(fixed['effective_attack'],0,10**9,'유탄 고정 피해 공격력')
        if 'acid_tiles' in spec:
            tile = spec['acid_tiles']
            _shape(tile, ('assume_area_center_radius_one','assume_refresh_two_rounds_no_damage'))
            if any(v is not True for v in tile.values()):
                raise ValueError('유탄 산성 타일 연구 가정 필요')
            secondary['acid_tiles'] = True
    intra_acid = 'intra_grenade_acid' in raw
    direct_prefix = recompute_support = threshold_prefix = occurrence_threshold = direct_threshold_support = False
    if intra_acid:
        opts = raw['intra_grenade_acid']
        timings = ('assume_direct_and_threshold_grants_deferred',
                   'assume_direct_grants_before_grenades_threshold_deferred',
                   'assume_direct_and_prefix_threshold_grants_before_grenades',
                   'assume_threshold_grants_before_next_occurrence')
        modes = ('grenade_hits_only','direct_prefix','prefix_threshold','each_occurrence')
        if not isinstance(opts,dict):
            raise ValueError('유탄 강산 갱신 설정 오류')
        if 'timing_mode' in opts:
            mode = opts['timing_mode']
            if type(mode) is not str or mode not in modes or any(flag in opts for flag in timings):
                raise ValueError('유탄 강산 갱신 모드 중복 또는 오류')
            opts = {k:v for k,v in opts.items() if k != 'timing_mode'}
            opts[timings[modes.index(mode)]] = True
        selected = [i for i,flag in enumerate(timings) if flag in opts]
        if len(selected) != 1:
            raise ValueError('유탄 강산 갱신 시점 하나 필요')
        level = selected[0]
        timing_flag = timings[level]
        direct_prefix, threshold_prefix, occurrence_threshold = level >= 1, level >= 2, level >= 3
        recompute_support = isinstance(opts,dict) and 'assume_recompute_existing_support_after_direct_grants' in opts
        direct_threshold_support = isinstance(opts,dict) and 'assume_direct_threshold_before_existing_support' in opts
        _shape(opts, ('assume_positive_existing_stack_hits_before_next_occurrence',
                      timing_flag, 'assume_action_end_commit_once') +
               (('assume_recompute_existing_support_after_direct_grants',) if recompute_support else ()) +
               (('assume_direct_threshold_before_existing_support',) if direct_threshold_support else ()))
        if direct_threshold_support and not (threshold_prefix and recompute_support):
            raise ValueError('직접 지수 임계치 지원 반영에는 기존 지원 재계산 및 임계치 연구 필요')
        if recompute_support and not direct_prefix:
            raise ValueError('기존 지원 피해 재계산에는 유탄 직전 강산 연구 필요')
        if any(v is not True for v in opts.values()) or extra is None or not (
                support_acid or (formula and 'strong_acid_defense' in raw['formula_by_target'])):
            raise ValueError('유탄 구간 강산 갱신에는 추가 효과 및 강산 방어 연구 필요')
    vulnerability = bool(formula and 'pre_attack_acid_vulnerability' in raw['formula_by_target'])
    if vulnerability and support_debuff and not support_mechty_keys:
        raise ValueError('유탄 산성 방어 디버프와 지원 집계에는 기타 수에서 미슈티 키 디버프 제외 가정 필요')
    return dict(pre_attack_acid_vulnerability=vulnerability,intra_grenade_acid=intra_acid,direct_acid_prefix=direct_prefix,threshold_prefix=threshold_prefix,occurrence_threshold=occurrence_threshold,recompute_existing_support=recompute_support,direct_threshold_support=direct_threshold_support,rank=rank,first_kind=raw['first_kind'],area_skill_id=expected_area,basic_skill_id=expected_basic,
                area_stability=3 if rank<4 else 5,damage=damage,extra_effects=extra,secondary_effects=secondary,
                carry_alternation=carry,basic_resource=resource,basic_bonus=bonus,
                damage_mode=FORMULA_MODE if formula else EXPLICIT_MODE,
                formula_receipts=formula_receipts,bonus_formula_receipts=bonus_receipts,
                support_formula_receipts=support_formula,support_strong_acid_defense=support_acid,support_guardian=support_guardian,support_movement=support_movement,
                support_debuff=support_debuff,support_enemy_defense=support_enemy_defense,support_mechty_keys=support_mechty_keys,
                enemy_buff_defense=bool(formula and 'enemy_buff_defense' in raw['formula_by_target']),
                critical_probability_research=bool(formula and raw['formula_by_target'].get('assume_independent_grenade_hits')),
                strong_acid_defense=bool(formula and 'strong_acid_defense' in raw['formula_by_target']),
                night_damage_buffs=bool(formula and 'night_damage_buffs' in raw['formula_by_target']))


def grenade_sequence(cfg, count, position, states, timing, chain, toxic, boundary, chain_rank, support=None, *, next_kind=None, dream_state=None, decisions=None, acid_snapshot=None, night_snapshot=None, enemy_defense_snapshot=None, direct_prefix=None, threshold_advance=None, terrain_targets=None, terrain_context=None, instability=frozenset()):
    """Replay conditional hits, resolving death spread before selecting next shot."""
    if cfg.get('strong_acid_defense') or cfg.get('support_strong_acid_defense'):
        _shape(acid_snapshot, ('counts','rank','mode'))
        counts = dict(acid_snapshot['counts']) if type(acid_snapshot['counts']) is dict else acid_snapshot['counts']
        if type(counts) is not dict or not set(counts) <= set(states):
            raise ValueError('유탄 강산 중첩 원장 오류')
        for tid, stacks in counts.items():
            _int(tid,1,1000000,'유탄 강산 대상')
            _int(stacks,0,15,'유탄 강산 중첩')
        _int(acid_snapshot['rank'],0,6,'강산 제공자 돌파')
        if acid_snapshot['mode'] not in ('per_stack_percent','single_percent'):
            raise ValueError('유탄 강산 방어 방식 오류')
    elif acid_snapshot is not None:
        raise ValueError('유탄 강산 원장 설정 불일치')
    if cfg.get('night_damage_buffs'):
        _shape(night_snapshot, ('sleep_stacks','excitement_stacks'))
        _int(night_snapshot['sleep_stacks'],0,2 if cfg['rank']<3 else 3,'유탄 꿀잠 중첩')
        _int(night_snapshot['excitement_stacks'],0,999,'유탄 꿈속 흥분 중첩')
    elif night_snapshot is not None:
        raise ValueError('유탄 밤 원장 설정 불일치')
    if cfg.get('enemy_buff_defense'):
        if type(enemy_defense_snapshot) is not dict or set(enemy_defense_snapshot) != set(states):
            raise ValueError('유탄 전체 대상 적 버프 원장 필요')
        for tid, value in enemy_defense_snapshot.items():
            _int(tid,1,1000000,'유탄 대상')
            _int(value,0,64000000,'유탄 적 버프 방어력')
    elif enemy_defense_snapshot is not None:
        raise ValueError('유탄 적 버프 원장 설정 불일치')
    intra_acid = cfg.get('intra_grenade_acid',False)
    if bool(cfg.get('direct_acid_prefix')) != (direct_prefix is not None):
        raise ValueError('유탄 직전 강산 원장 설정 불일치')
    if direct_prefix is not None and direct_prefix['before_grenades'] != counts:
        raise ValueError('유탄 직전 강산 중첩 불일치')
    if bool(cfg.get('occurrence_threshold')) != (threshold_advance is not None):
        raise ValueError('유탄 타격별 지수 원장 설정 불일치')
    if intra_acid:
        initial_counts = dict(counts)
        acid_cap = 10 if acid_snapshot['rank'] < 2 else 15
        acid_gain = 1 if acid_snapshot['rank'] < 2 else 2
        if any(n > acid_cap for n in counts.values()):
            raise ValueError('유탄 강산 돌파별 상한 초과')
        counts = {tid:n for tid,n in counts.items() if n and states[tid]['hp']}
        def advance_acid(hits, source):
            grants = []
            for hit in hits:
                tid = hit['target_id']
                if not counts.get(tid) or not hit['assumed_damage'] or not states[tid]['hp']:
                    continue
                old = counts[tid]
                counts[tid] = min(acid_cap, old + acid_gain)
                grants.append(dict(target_id=tid,source=source,stacks_before=old,
                                   stacks_after=counts[tid],nominal_gain=acid_gain))
            return grants
    if terrain_targets is not None and (not isinstance(terrain_targets,frozenset) or not terrain_targets <= set(states)):
        raise ValueError('독장 유탄 대상 원장 오류')
    origin=dict(position[3])[1051]
    areas=position_areas(position)
    initial_terrain_targets = terrain_targets
    if terrain_context is not None:
        if terrain_targets is None:
            raise ValueError('독장 즉시 갱신에는 약점 원장 필요')
        terrain_tiles = terrain_context['tiles']
        terrain_targets = acid_tile_weakness_targets(terrain_tiles,areas,states,terrain_context['native'])
    anchors=dict(position[1])
    events, deaths, reports = [], [], []
    total=loss=overkill=0
    blocking=None
    extra=cfg.get('extra_effects')
    secondary=cfg.get('secondary_effects',{})
    if extra is not None and support is None:
        raise ValueError('유탄 추가 효과에는 공간 지원 상태 필요')
    if cfg.get('support_guardian'):
        _int(support.get('guardian_remaining'),0,2,'꿈속 수호자 잔여 턴')
    if cfg.get('support_movement'):
        _int(support.get('movement_remaining'),0,10,'페리티아 잔여 이동력')
    for flag, field, upper in (('support_debuff','debuff_counts',66),('support_enemy_defense','enemy_buff_defense',64000000),('support_mechty_keys','mechty_key_counts',2)):
        if cfg.get(flag):
            values = support.get(field)
            if type(values) is not dict or set(values) != set(states):
                raise ValueError('유탄 지원 전체 대상 상태 원장 필요')
            for tid, value in values.items():
                _int(tid,1,1000000,'유탄 지원 대상')
                _int(value,0,upper,'유탄 지원 대상 상태')
    if cfg.get('support_debuff') and support.get('leap') is not True:
        raise ValueError('유탄 지원 디버프 보정은 도약 필요')
    used=support['used'] if support is not None else 0
    kind=cfg['first_kind'] if next_kind is None else next_kind
    if kind not in ('area','basic') or (next_kind is not None and not cfg.get('carry_alternation')):
        raise ValueError('유탄 교대 상태 오류')
    initial_kind=kind
    bonus = cfg.get('basic_bonus')
    if bonus is not None:
        if (type(dream_state) is not tuple or len(dream_state)!=2 or
                any(type(v) is not int for v in dream_state) or
                not 0<=dream_state[0]<=3 or not 0<=dream_state[1]<=2):
            raise ValueError('유탄 일반공격 강화 꿈 상태 필요')
        initial_dream = dream_state
    for index in range(count):
        living=[i for i in sorted(areas) if states[i]['hp']]
        if not living:
            break
        if terrain_context is not None:
            terrain_targets = acid_tile_weakness_targets(terrain_tiles,areas,states,terrain_context['native'])
        center=min(living,key=lambda i:(footprint_distance((origin,),areas[i]),i))
        targets=[center] if kind=='basic' else [i for i in living if footprint_distance((anchors[center],),areas[i])<=3]
        nominal=cfg['area_stability'] if kind=='area' else 5
        sid=cfg[kind+'_skill_id']
        hits, seeds, pending = [], [], []
        def apply_hits(target_ids, damage_rows, prefix, stability, source):
            nonlocal total,loss,overkill
            output=[]
            for tid in target_ids:
                old=states[tid]
                damage=damage_rows[tid][prefix+('_broken' if old['broken'] else '_unbroken')]
                effective_stability=instability_stability(stability,tid,instability)
                new=dict(old,hp=max(0,old['hp']-damage),stability=max(0,old['stability']-effective_stability))
                if old['stability']>0 and new['stability']==0 and not old['broken']:
                    if timing=='immediate_zero':
                        new['broken']=True
                    else:
                        pending.append(tid)
                states[tid]=new
                lost=old['hp']-new['hp']
                total+=damage
                loss+=lost
                overkill+=damage-lost
                output.append(dict(target_id=tid,before=dict(old),after=dict(new),assumed_damage=damage,
                                 effective_hp_loss=lost,overkill=damage-lost,nominal_stability_argument=effective_stability))
                if effective_stability!=stability:
                    output[-1]['instability_research'] = dict(buff_id=262102,base_stability=stability,bonus=1,actual_application_confirmed=False)
                if not new['hp']:
                    seeds.append(tid)
                    deaths.append(dict(target_id=tid,turn=boundary[0],action_index=boundary[1],source=source,grenade_index=index+1))
            return output
        enhanced = bonus is not None and kind=='basic' and dream_state[1]>0
        damage_rows = bonus if enhanced else cfg['damage']
        formula_rows = cfg.get('bonus_formula_receipts') if enhanced else cfg.get('formula_receipts')
        resolved = {}
        if formula_rows is not None:
            # Resolve every target of this shot before applying any damage.
            damage_rows = {}
            for tid in targets:
                broken = states[tid]['broken']
                key = kind + ('_broken' if broken else '_unbroken')
                base_row = formula_rows[tid][key]
                if night_snapshot is not None:
                    base_row = apply_night_damage_buffs(base_row, **night_snapshot)
                if cfg.get('enemy_buff_defense'):
                    base_row = apply_support_enemy_defense(base_row, enemy_defense_snapshot[tid])
                if cfg.get('strong_acid_defense'):
                    base_row = apply_strong_acid_defense(base_row, counts.get(tid,0), acid_snapshot['rank'], acid_snapshot['mode'])
                    if intra_acid:
                        base_row['strong_acid_defense']['snapshot'] = 'before_grenade_occurrence'
                if cfg.get('pre_attack_acid_vulnerability'):
                    base_row = apply_grenade_vulnerability(base_row)
                if terrain_targets is not None and tid in terrain_targets:
                    base_row = apply_grenade_terrain_weakness(base_row)
                    if terrain_context is not None:
                        base_row['terrain_weakness']['snapshot']='before_grenade_occurrence'
                row, blocking = resolve_formula_hit(base_row, decisions,
                    boundary, index+1, tid, kind, broken)
                if blocking is not None:
                    break
                resolved[tid] = row
                damage_rows[tid] = {key: row['damage']}
            if blocking is not None:
                break
        vulnerability_grants = []
        if cfg.get('pre_attack_acid_vulnerability'):
            for tid in targets:
                old = dict(states[tid].get('mechty_key_debuffs',()))
                before = old.get(341101,0)
                old[341101] = max(before,1)
                states[tid] = dict(states[tid],mechty_key_debuffs=tuple(sorted(old.items())))
                vulnerability_grants.append(dict(target_id=tid,buff_id=341101,remaining_before=before,remaining_after=old[341101]))
        hits=apply_hits(targets,damage_rows,kind,nominal,'mechty_grenade')
        for hit in hits:
            if hit['target_id'] in resolved:
                hit['formula_research'] = resolved[hit['target_id']]
        event=dict(index=index+1,kind=kind,candidate_skill_id=sid,center_target_id=center,
                   center_tile=list(anchors[center]),nearest_distance=footprint_distance((origin,),areas[center]),
                   hits=hits,action_end_break_target_ids=pending)
        if cfg.get('pre_attack_acid_vulnerability'):
            event['pre_attack_acid_vulnerability'] = dict(grants=vulnerability_grants,actual_application_confirmed=False)
        if intra_acid:
            event['intra_grenade_acid_grants'] = advance_acid(hits,'mechty_grenade_acid_damage')
        if bonus is not None:
            old_dream = dream_state
            if kind=='basic':
                dream_state = (dream_state[0],0)
            elif dream_state[0]:
                dream_state = (dream_state[0],2)
            event['basic_bonus'] = dict(before_remaining=old_dream[1],after_remaining=dream_state[1],
                consumed=enhanced,granted=kind=='area' and bool(old_dream[0]),
                damage_row='enhanced' if enhanced else 'base',dream_active=bool(old_dream[0]))
        if kind=='area' and 'fixed_attack' in secondary:
            fixed_hits=[]
            fixed_damage=secondary['fixed_attack']//2
            for h in hits:
                tid=h['target_id']
                old=states[tid]
                if not old['hp']:
                    continue
                hp=max(0,old['hp']-fixed_damage)
                states[tid]=dict(old,hp=hp)
                lost=old['hp']-hp
                total+=fixed_damage
                loss+=lost
                overkill+=fixed_damage-lost
                fixed_hits.append(dict(target_id=tid,buff_id=10510503,candidate_skill_id=1051090852,
                    assumed_damage=fixed_damage,effective_hp_loss=lost,overkill=fixed_damage-lost,
                    hp_before=old['hp'],hp_after=hp))
                if not hp:
                    seeds.append(tid)
                    deaths.append(dict(target_id=tid,turn=boundary[0],action_index=boundary[1],source='mechty_grenade_fixed',grenade_index=index+1))
            event['fixed_hits']=fixed_hits
        if kind=='area' and secondary.get('acid_tiles'):
            event['acid_tile_candidate_skill_id']=1051090812
        if terrain_context is not None:
            event['terrain_weakness_before_grenade'] = sorted(terrain_targets)
            if 'acid_tile_candidate_skill_id' in event:
                terrain_tiles, tile_report = acid_tile_cast(terrain_tiles,event['center_tile'],terrain_context['geometry'],ownership=terrain_context['ownership'],source_skill_id=event['acid_tile_candidate_skill_id'])
                event['provisional_acid_tiles'] = tile_report
            terrain_targets = acid_tile_weakness_targets(terrain_tiles,areas,states,terrain_context['native'])
            event['terrain_weakness_before_support'] = sorted(terrain_targets)
        if extra is not None:
            event['acid_occurrence_positive']=any(h['assumed_damage']>0 for h in hits)
            if threshold_advance is not None:
                counts, event['grenade_threshold_research'] = threshold_advance(counts, states, event, 'grenade')
            receipt=dict(used_before=used,used_after=used,cap=support['cap'],fired=False,hits=[],
                         selected_target_id=None,eligible_target_ids=[],nominal_gain=0)
            if kind!='area':
                receipt['reason']='single_target_grenade'
            elif used>=support['cap']:
                receipt['reason']='nominal_turn_cap'
            else:
                provider=dict(position[3])[1021]
                distances={h['target_id']:footprint_distance((provider,),areas[h['target_id']])
                           for h in hits if h['assumed_damage']>0 and states[h['target_id']]['hp']}
                eligible=sorted((i for i,d in distances.items() if d<=support['radius']),key=lambda i:(i!=center,distances[i],i))
                receipt.update(eligible_target_ids=eligible,distances=distances,radius=support['radius'])
                if eligible:
                    selected=eligible[0]
                    skill=nominal_support_skill(support['rank'],support['leap'],used+1)
                    enhanced=skill==102109081
                    ids=[selected]
                    if enhanced:
                        x,y=anchors[selected]
                        ids.extend(i for i,area in sorted(areas.items()) if i!=selected and states[i]['hp'] and
                                   any(max(abs(u-x),abs(v-y))<=1 for u,v in area))
                    prefix='leap' if enhanced else 'normal'
                    support_rows=extra
                    support_resolved={}
                    if cfg.get('support_formula_receipts') is not None:
                        support_rows={}
                        for tid in ids:
                            broken=states[tid]['broken']
                            key=prefix+('_broken' if broken else '_unbroken')
                            row=cfg['support_formula_receipts'][tid][key]
                            if cfg.get('support_guardian'):
                                row=apply_support_guardian(row,support['guardian_remaining'])
                            if cfg.get('support_movement'):
                                row=apply_support_movement(row,support['movement_remaining'])
                            if cfg.get('support_debuff') and enhanced:
                                key_count = support['mechty_key_counts'][tid] if cfg.get('support_mechty_keys') else None
                                if cfg.get('pre_attack_acid_vulnerability'):
                                    key_count = len({bid for bid,remaining in states[tid].get('mechty_key_debuffs',()) if remaining>0})
                                row=apply_support_debuff(row,support['debuff_counts'][tid],key_count)
                                if cfg.get('pre_attack_acid_vulnerability'):
                                    row['debuff']['snapshot'] = 'before_grenade_support_occurrence'
                            if cfg.get('support_enemy_defense'):
                                row=apply_support_enemy_defense(row,support['enemy_buff_defense'][tid])
                            if cfg.get('support_strong_acid_defense'):
                                row=apply_strong_acid_defense(row,counts.get(tid,0),acid_snapshot['rank'],acid_snapshot['mode'])
                                if intra_acid:
                                    row['strong_acid_defense']['snapshot']='before_grenade_support_occurrence'
                            if enhanced and cfg.get('pre_attack_acid_vulnerability') and dict(states[tid].get('mechty_key_debuffs',())).get(341101,0)>0:
                                row = apply_grenade_vulnerability(row)
                            if enhanced and terrain_targets is not None and tid in terrain_targets:
                                row = apply_grenade_terrain_weakness(row)
                                if terrain_context is not None:
                                    row['terrain_weakness']['snapshot']='before_grenade_support_occurrence'
                            row,blocking=resolve_formula_hit(row,decisions,boundary,index+1,tid,prefix,broken,namespace='mechty_grenade_support')
                            if blocking is not None:
                                break
                            support_resolved[tid]=row
                            support_rows[tid]={key:row['damage']}
                        if blocking is not None:
                            break
                    support_hits=apply_hits(ids,support_rows,prefix,2 if enhanced else 1,'mechty_grenade_support')
                    for hit in support_hits:
                        if hit['target_id'] in support_resolved:
                            hit['formula_research']=support_resolved[hit['target_id']]
                    if intra_acid and enhanced:
                        event['intra_grenade_acid_grants'].extend(advance_acid(support_hits,'mechty_grenade_acid_support_damage'))
                    if cfg.get('support_guardian') and support['guardian_remaining']:
                        receipt['mechty_guardian_activation']=dict(parent_buff_id=105107,temporary_child_buff_id=1051072,
                            bonus_percent=30,target_ids=ids,actual_application_confirmed=False)
                    used+=1
                    receipt.update(fired=True,selected_target_id=selected,skill_id=skill,used_after=used,
                                   nominal_gain=support['gain'],hits=support_hits)
                else:
                    receipt['reason']='no_eligible_surviving_positive_hit'
            event['support']=receipt
            if threshold_advance is not None:
                counts, event['support_threshold_research'] = threshold_advance(counts, states, event, 'support')
        for tid in pending:
            states[tid]['broken']=True
        events.append(event)
        if chain is not None and seeds:
            eligible={i for i,v in states.items() if v['hp']}|set(seeds)
            local=dict(chain,active_toxic_ids=sorted(toxic & eligible))
            local=grenade_death_snapshot(local,counts if intra_acid else None,states,intra_acid=intra_acid)
            synthetic=dict(final_targets=states,observed_deaths=[dict(target_id=i,cause=dict(turn=boundary[0],action_index=boundary[1]),
                linked_death_burst_occurrence=None) for i in seeds])
            burst=_chain(local,synthetic,boundary,chain_rank,allow_unused=True,decisions=decisions,phase=f'grenade_death_{index+1}')
            for event in burst['bursts']:
                for hit in event['hits']:
                    tid=hit['target_id']
                    states[tid]['hp']=hit['hp_after']
                    total+=hit['assumed_damage']
                    loss+=hit['effective_hp_loss']
                    overkill+=hit['overkill']
                    if not hit['hp_after']:
                        deaths.append(dict(target_id=tid,turn=boundary[0],action_index=boundary[1],death_burst_origin=event['origin'],grenade_index=index+1))
            toxic=set(burst['projected_active_toxic_ids'])
            burst['projected_death_seeds']=burst.pop('observed_death_seeds')
            burst['queue_order']='projected_seed_order_then_target_id_fifo'
            reports.append(dict(turn=boundary[0],action_index=boundary[1],grenade_index=index+1,**burst))
            if not burst['complete']:
                blocking=burst.get('blocking') or dict(reason='missing_death_burst_damage',missing=burst['missing_damage'])
                break
        kind='basic' if kind=='area' else 'area'
    receipt=dict(nominal_count=count,executed_count=len(events),events=events,complete=blocking is None,
                 skipped_no_live_target=count-len(events) if blocking is None else 0,
                 actual_runtime_confirmed=False,damage_mode=cfg.get('damage_mode',EXPLICIT_MODE),
                 extra_support_and_resource_effects_omitted=extra is None,secondary_skill_effects_omitted=not secondary)
    if terrain_targets is not None:
        receipt['terrain_weakness_research'] = dict(eligible_target_ids=sorted(initial_terrain_targets),snapshot='pre_cast',explicit_damage_excluded=True,actual_application_confirmed=False)
        if terrain_context is not None:
            receipt['terrain_weakness_research'].update(snapshot='before_each_grenade_and_support',
                direct_prefix=terrain_context.get('direct_receipt'),provisional_tiles=acid_tile_receipt(terrain_tiles),
                complete=blocking is None,action_end_commit_once=True)
    if cfg.get('pre_attack_acid_vulnerability'):
        receipt['pre_attack_acid_vulnerability_research'] = dict(buff_id=341101,nominal_duration=1,actual_application_confirmed=False)
    if intra_acid:
        receipt['intra_grenade_acid_research'] = dict(stacks_before=initial_counts,
            provisional_stacks_after={tid:n for tid,n in counts.items() if states[tid]['hp']},
            complete=blocking is None,cap=acid_cap,existing_hit_gain=acid_gain,
            direct_and_threshold_grants_deferred=not cfg.get('direct_acid_prefix'),
            threshold_grants_deferred=not cfg.get('threshold_prefix'),action_end_commit_once=True,actual_application_confirmed=False)
    if cfg.get('threshold_prefix'):
        receipt['intra_grenade_acid_research']['grenade_threshold_grants_deferred'] = not cfg.get('occurrence_threshold',False)
    if direct_prefix is not None:
        receipt['direct_acid_prefix_research'] = dict(direct_prefix,complete=blocking is None)
    if cfg.get('strong_acid_defense'):
        receipt['strong_acid_defense_research'] = dict(snapshot='before_each_occurrence' if intra_acid else 'action_start',provider_rank=acid_snapshot['rank'],
            mode=acid_snapshot['mode'],stacks_by_target=initial_counts if intra_acid else dict(counts),actual_application_confirmed=False)
    if cfg.get('support_strong_acid_defense'):
        receipt['support_strong_acid_defense_research'] = dict(snapshot='before_each_occurrence' if intra_acid else 'action_start',provider_rank=acid_snapshot['rank'],
            mode=acid_snapshot['mode'],stacks_by_target=initial_counts if intra_acid else dict(counts),actual_application_confirmed=False)
    if cfg.get('support_movement'):
        receipt['support_movement_research'] = dict(snapshot='action_start',remaining=support['movement_remaining'],
            bonus_percent=min(support['movement_remaining'],3)*10,actual_application_confirmed=False)
    for flag, field in (('support_debuff','debuff_counts'),('support_enemy_defense','enemy_buff_defense')):
        if cfg.get(flag):
            receipt[flag+'_research'] = dict(snapshot='action_start',by_target=dict(support[field]),actual_application_confirmed=False)
    if cfg.get('enemy_buff_defense'):
        receipt['enemy_buff_defense_research'] = dict(snapshot='action_start',by_target=dict(enemy_defense_snapshot),actual_application_confirmed=False)
    if cfg.get('support_mechty_keys'):
        receipt['support_mechty_keys_research'] = dict(snapshot='action_start',by_target=dict(support['mechty_key_counts']),actual_application_confirmed=False)
    if night_snapshot is not None:
        receipt['night_damage_buffs_research'] = dict(**night_snapshot,snapshot='action_start',actual_application_confirmed=False)
    if cfg.get('critical_probability_research'):
        receipt.update(independent_grenade_hits_assumed=True, actual_critical_distribution_confirmed=False)
    if cfg.get('carry_alternation'):
        receipt.update(alternation_mode='carry',first_kind=initial_kind,
                       next_kind=(initial_kind if len(events)%2==0 else ('basic' if initial_kind=='area' else 'area')) if blocking is None else None)
    if bonus is not None:
        receipt['basic_bonus'] = dict(before_remaining=initial_dream[1],
            after_remaining=dream_state[1] if blocking is None else None,
            dream_remaining=initial_dream[0],complete=blocking is None,
            damage_mode='additive_formula_research' if cfg.get('formula_receipts') is not None else 'separate_explicit_final_damage')
    if secondary:
        receipt.update(secondary_fixed_damage_research='fixed_attack' in secondary,
                       secondary_acid_tile_research=bool(secondary.get('acid_tiles')))
    if extra is not None:
        receipt.update(support_used_before=support['used'],support_used_after=used,
                       support_damage_mode=FORMULA_MODE if cfg.get('support_formula_receipts') is not None else EXPLICIT_MODE)
    return receipt,deaths,reports,toxic,total,loss,overkill,blocking


def configure_roster_grenades(raw):
    """Single surviving target; opt-in panel formula or legacy final damage."""
    formula = isinstance(raw, dict) and 'panel_formula' in raw
    mode_fields = ('panel_formula',) if formula else ('area_damage','basic_damage','assume_final_damage_includes_bonuses')
    _shape(raw, ('first_kind','assume_reset_each_action','assume_single_surviving_target',
                 'assume_omit_secondary_effects') + mode_fields + tuple(k for k in ('assume_positive_grenades_count_for_klukai','assume_area_grenade_triggers_support') if k in raw))
    if raw['first_kind'] not in ('area','basic') or any(
            v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('몽유 유탄 명시 연구 가정 필요')
    if formula:
        spec = raw['panel_formula']
        flags = ('assume_community_formula','assume_both_acid','assume_shared_cast_panel',
                 'assume_action_end_buffs_start_defense','assume_additive_sleepwalking_excluded',
                 'assume_omit_dynamic_key_equipment_and_secondary_effects')
        _shape(spec, ('area','basic') + flags)
        if any(spec[k] is not True for k in flags):
            raise ValueError('몽유 유탄 패널 공식 연구 가정 필요')
        for kind in ('area','basic'):
            row = spec[kind]
            _shape(row, ('weakness_count','cover_multiplier','other_effects'))
            _int(row['weakness_count'],0,2,'유탄 약점 수')
            if not 0 <= _number(row['cover_multiplier'],'유탄 엄폐') <= 1:
                raise ValueError('유탄 엄폐 범위 오류')
            _shape(row['other_effects'], _EFFECTS)
            effects = {k:_number(v,k) for k,v in row['other_effects'].items()}
            if effects['fixed_damage'] != 0 or effects['damage_bonus_percent'] < -100 or effects['attack_buff_percent'] <= -100:
                raise ValueError('유탄 고정 피해 생략 및 기본 효과 범위 필요')
    else:
        for kind in ('area','basic'):
            _int(raw[kind+'_damage'],0,LIMIT,'몽유 유탄 최종 피해')
    return raw
