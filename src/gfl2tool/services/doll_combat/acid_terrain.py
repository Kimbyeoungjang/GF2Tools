"""Audited poison terrain semantics; independent observations, never scored damage."""
from .receipts import _shape, _int, _bool
from .acid_matrix_death_chain import _chain


def nominal_acid_terrain():
    return dict(terrain_id=51100, name_ko='독장', weakness='poison',
                dictionary_target_scope='enemy', available_display_scopes=['ally','enemy','all'],
                action_end_fixed_attack_permille=500, action_end_debuff_id=262102,
                cell_display_debuff_id=262101, debuff_name_ko='불안정I',
                nominal_debuff_turns=2, nominal_debuff_stacks=1,
                stability_damage_received_add=1, runtime_scope_confirmed=False,
                runtime_rounding_confirmed=False, runtime_trigger_count_confirmed=False,
                damage_scoring=False)


def compile_terrain_observations(raw):
    """Explicit external observations, without inferring actor, owner or trigger count."""
    if type(raw) is not list or not 1<=len(raw)<=256:
        raise ValueError('독장 관측 1~256개 필요')
    result = []
    seen = set()
    for row in raw:
        _shape(row, ('observation_id','target_relation','target_scope','overlap_cells',
                     'alive_before_effect','action_ended','creator_attack'))
        oid = _int(row['observation_id'],1,10**6,'관측 ID')
        if oid in seen:
            raise ValueError('관측 ID 중복')
        seen.add(oid)
        relation,scope = row['target_relation'],row['target_scope']
        if relation not in ('ally','enemy') or scope not in ('ally','enemy','all'):
            raise ValueError('독장 대상 범위 오류')
        cells = _int(row['overlap_cells'],0,10000,'독장 접촉 칸 수')
        alive,ended = _bool(row['alive_before_effect']),_bool(row['action_ended'])
        attack = _int(row['creator_attack'],0,10**9,'독장 부여자 공격력')
        weakness = bool(cells and alive and scope in (relation,'all'))
        eligible = weakness and ended
        result.append(dict(observation_id=oid,nominal_weakness_condition_met=weakness,
            nominal_action_end_condition_met=eligible, overlap_cells=cells,
            nominal_fixed_damage_per_trigger_numerator=attack if eligible else 0,
            nominal_fixed_damage_per_trigger_denominator=2,
            nominal_floor_candidate=attack//2 if eligible else 0,
            nominal_ceil_candidate=(attack+1)//2 if eligible else 0,
            nominal_debuff_id=262102 if eligible else None,
            nominal_debuff_turns=2 if eligible else 0,
            nominal_stability_damage_received_add=1 if eligible else 0,
            total_damage=None, runtime_trigger_count_confirmed=False,
            runtime_rounding_confirmed=False))
    return dict(scope='independent_explicit_observations',damage_scoring=False,observations=result)


def configure_instability(raw, states):
    """Explicit observed grants, with an opt-in global-round duration hypothesis."""
    _shape(raw, ('grants','assume_two_global_rounds','assume_positive_stability_only',
                 'assume_base_excludes_instability'))
    if any(raw[k] is not True for k in raw if k.startswith('assume_')):
        raise ValueError('불안정I 연구 가정 필요')
    rows = raw['grants']
    if type(rows) is not list or len(rows)>256:
        raise ValueError('불안정I 부여 목록 오류')
    grants = set()
    for row in rows:
        _shape(row, ('target_id','first_active_turn'))
        tid = _int(row['target_id'],1,1000000,'불안정I 대상')
        turn = _int(row['first_active_turn'],1,1000000,'불안정I 시작 턴')
        if tid not in states or (tid,turn) in grants:
            raise ValueError('불안정I 미등록 대상 또는 중복 부여')
        grants.add((tid,turn))
    return tuple(sorted(grants))


def configure_instability_cleanse(raw, states):
    """Observed removal of buff 262102 before allied actions, not a cleanse AI."""
    _shape(raw, ('events','assume_observed_removal','assume_before_allied_actions'))
    if raw['assume_observed_removal'] is not True or raw['assume_before_allied_actions'] is not True:
        raise ValueError('불안정I 정화 관측 및 시점 가정 필요')
    rows = raw['events']
    if type(rows) is not list or not 1<=len(rows)<=256:
        raise ValueError('불안정I 정화 목록 오류')
    events = set()
    for row in rows:
        _shape(row, ('target_id','turn'))
        tid = _int(row['target_id'],1,1000000,'불안정I 정화 대상')
        turn = _int(row['turn'],1,1000000,'불안정I 정화 턴')
        if tid not in states or (tid,turn) in events:
            raise ValueError('불안정I 정화 미등록 대상 또는 중복')
        events.add((tid,turn))
    return tuple(sorted(events))


def instability_targets(grants, turn, cleanses=()):
    return frozenset(tid for tid,start in grants if start<=turn<start+2
        and not any(i==tid and start<=removed<=turn for i,removed in cleanses))


def advance_terrain_instability(states, turn, cleanses=(), *, interleaved=False):
    """Prune expired/observed-cleansed automatic grants without mutating siblings.

    A scheduled end-of-round grant starts at until-2. A later grant survives
    an earlier removal, including a new grant after this round's cleanse.
    Interleaved grants start at until-2 after the round-start cleanse,
    so only removals from the following round can cancel them.
    """
    active = {tid for tid,st in states.items() if 'terrain_instability_until' in st
        and st['terrain_instability_until']>turn
        and not any(i==tid and st['terrain_instability_until']-2+int(interleaved)<=removed<=turn for i,removed in cleanses)}
    return {tid:{k:v for k,v in st.items() if k!='terrain_instability_until' or tid in active} for tid,st in states.items()}


def instability_stability(nominal, target_id, active):
    """Do not turn a non-stability hit into a stability hit, or stack identical buffs."""
    return nominal+int(nominal>0 and target_id in active)


def configure_action_end_probe(raw, states):
    """Explicit terminal checkpoint only; never insert an enemy action into combat."""
    _shape(raw, ('target_ids','rounding','assume_one_trigger_per_target','assume_no_followup'))
    if raw['rounding'] not in ('floor','ceil') or raw['assume_one_trigger_per_target'] is not True or raw['assume_no_followup'] is not True:
        raise ValueError('독장 종료 관측 가정 필요')
    ids = raw['target_ids']
    if type(ids) is not list or not ids or any(type(i) is not int or i not in states for i in ids) or len(set(ids))!=len(ids):
        raise ValueError('독장 종료 관측 대상 오류')
    return dict(target_ids=tuple(sorted(ids)),rounding=raw['rounding'])


def action_end_probe(config, contacts, states):
    """Conditional fixed HP loss at the final checkpoint, outside scored paths."""
    by_target = {r['target_id']:r['tiles'] for r in contacts['targets']}
    rows = []
    for tid in config['target_ids']:
        hp = states[tid]['hp']
        tiles = by_target.get(tid,[])
        row = dict(target_id=tid,hp_before=hp,overlap_cells=len(tiles),status='no_eligible_contact',
            assumed_damage=0,effective_hp_loss=0,overkill=0,hp_after=hp,instability_grant=None)
        if hp==0:
            row['status'] = 'already_dead'
        elif tiles:
            # Only the allied Mechty owner has a known relation in this model.
            unknown = any(t.get('owner_doll_id')!=1051 or t.get('target_scope') not in ('ally','enemy','all') for t in tiles)
            eligible = [t for t in tiles if t.get('owner_doll_id')==1051 and t.get('target_scope') in ('enemy','all')]
            attacks = {t.get('creator_attack') for t in eligible}
            if unknown or None in attacks or len(attacks)>1:
                row.update(status='unresolved_owner_scope_or_attack',assumed_damage=None,effective_hp_loss=None,overkill=None,hp_after=None)
            elif eligible:
                attack = next(iter(attacks))
                damage = (attack+int(config['rounding']=='ceil'))//2
                after = max(0,hp-damage)
                row.update(status='resolved_under_assumptions',creator_attack=attack,
                    assumed_damage=damage,effective_hp_loss=min(hp,damage),overkill=max(0,damage-hp),hp_after=after,
                    instability_grant=dict(buff_id=262102,nominal_turns=2,stacks=1) if after>0 else None)
        rows.append(row)
    complete = all(r['hp_after'] is not None for r in rows)
    return dict(scope='explicit_terminal_enemy_action_end_probe',rounding=config['rounding'],
        complete=complete,damage_scoring=False,followup_events_modeled=False,
        total_effective_hp_loss=sum(r['effective_hp_loss'] for r in rows) if complete else None,targets=rows)


def configure_action_end_schedule(raw, states):
    """Explicit enemy end events after a round or a fixed allied action boundary."""
    if isinstance(raw,dict) and 'boundary_mode' in raw:
        modes = {
            'round_end': ('assume_after_all_allied_actions','assume_instability_next_two_rounds'),
            'fixed_action': ('assume_after_explicit_allied_action','assume_instability_current_and_next_round'),
            'execution_ordinal': ('assume_after_explicit_allied_action','assume_instability_current_and_next_round','assume_projected_execution_boundary'),
        }
        mode = raw['boundary_mode']
        flags = {flag for group in modes.values() for flag in group}
        if type(mode) is not str or mode not in modes or flags.intersection(raw):
            raise ValueError('독장 예약 경계 모드 중복 또는 오류')
        raw = {k:v for k,v in raw.items() if k != 'boundary_mode'}
        raw.update({flag:True for flag in modes[mode]})
    interleaved = 'assume_after_explicit_allied_action' in raw
    projected = 'assume_projected_execution_boundary' in raw
    if projected and not interleaved:
        raise ValueError('독장 실행 경계 가정은 교차 예약 필요')
    timing_fields = ('assume_after_explicit_allied_action','assume_instability_current_and_next_round') if interleaved else ('assume_after_all_allied_actions','assume_instability_next_two_rounds')
    _shape(raw, ('events','rounding','assume_one_trigger_per_target','assume_base_excludes_instability') + timing_fields +
           (('assume_terrain_deaths_before_bursts',) if 'assume_terrain_deaths_before_bursts' in raw else ()) +
           (('assume_projected_execution_boundary',) if projected else ()))
    if raw['rounding'] not in ('floor','ceil') or any(v is not True for k,v in raw.items() if k.startswith('assume_')):
        raise ValueError('독장 행동 종료 예약 가정 필요')
    events = raw['events']
    if type(events) is not list or not 1<=len(events)<=256:
        raise ValueError('독장 행동 종료 예약 목록 오류')
    by_turn = {}
    for row in events:
        _shape(row, ('turn','target_ids') + (('after_action_index',) if interleaved else ()))
        turn = _int(row['turn'],1,1000000,'독장 행동 종료 턴')
        key = (turn,_int(row['after_action_index'],1,1000000,'독장 선행 아군 행동 번호')) if interleaved else turn
        ids = row['target_ids']
        if key in by_turn or type(ids) is not list or not ids or any(type(i) is not int or i not in states for i in ids) or len(set(ids))!=len(ids):
            raise ValueError('독장 행동 종료 턴/대상 중복 또는 미등록')
        by_turn[key] = tuple(sorted(ids))
    return dict(events=by_turn,rounding=raw['rounding'],interleaved=interleaved,
                projected_boundary=projected,terrain_death_chain=raw.get('assume_terrain_deaths_before_bursts',False))


def apply_scheduled_action_end(config, turn, contacts, states, active_toxic, *, chain=None, rank=None, boundary=None, decisions=None):
    """Atomic batch of terrain hits, then optional explicit death-chain replay."""
    interleaved = config.get('interleaved',False)
    report = action_end_probe(dict(target_ids=config['events'][boundary if interleaved else turn],rounding=config['rounding']),contacts,states)
    report.update(scope='scheduled_enemy_action_end_after_explicit_allied_action' if interleaved else 'scheduled_enemy_action_end_after_allied_round',turn=turn,damage_scoring=True)
    if interleaved:
        report['after_action_index'] = boundary[1]
        if config.get('projected_boundary'):
            report['boundary_mode'] = 'projected_execution_ordinal'
    if not report['complete']:
        report['blocking_reason'] = 'unresolved_terrain_contact'
    seeds = [r['target_id'] for r in report['targets'] if r['hp_before']>0 and r['hp_after']==0]
    needs_chain = bool(set(seeds) & active_toxic)
    if report['complete'] and needs_chain and not (config.get('terrain_death_chain') and chain is not None and chain['provider_alive'] and rank is not None and boundary is not None):
        report.update(complete=False,blocking_reason='terrain_toxic_death_chain_unmodeled',total_effective_hp_loss=None)
    if not report['complete']:
        return states,report
    updated = {tid:dict(st) for tid,st in states.items()}
    for row in report['targets']:
        st = updated[row['target_id']]
        st['hp'] = row['hp_after']
        if row['instability_grant']:
            st['terrain_instability_until'] = turn+(2 if interleaved else 3)
        elif not st['hp']:
            st.pop('terrain_instability_until',None)
    if needs_chain:
        eligible = {tid for tid,st in updated.items() if st['hp']} | set(seeds)
        cfg = dict(chain,active_toxic_ids=sorted(active_toxic & eligible))
        synthetic = dict(final_targets=updated,observed_deaths=[dict(target_id=tid,
            cause=dict(turn=boundary[0],action_index=boundary[1]),linked_death_burst_occurrence=None) for tid in seeds])
        burst = _chain(cfg,synthetic,boundary,rank,allow_unused=True,decisions=decisions,phase="terrain_death")
        burst['projected_death_seeds'] = burst.pop('observed_death_seeds')
        burst['queue_order'] = 'projected_seed_order_then_target_id_fifo'
        burst['source'] = 'scheduled_terrain_action_end'
        report['death_chain'] = burst
        if not burst['complete']:
            report.update(complete=False,blocking_reason='unresolved_terrain_death_critical' if burst.get('blocking') else 'missing_terrain_death_burst_damage',total_effective_hp_loss=None)
            return states,report
        for tid,hp in burst['projected_hp'].items():
            updated[tid]['hp'] = hp
            if not hp:
                updated[tid].pop('terrain_instability_until',None)
        report['total_effective_hp_loss'] += sum(h['effective_hp_loss'] for e in burst['bursts'] for h in e['hits'])
        report['followup_events_modeled'] = True
        report['total_terrain_effective_hp_loss'] = sum(r['effective_hp_loss'] for r in report['targets'])
        report['total_chain_effective_hp_loss'] = report['total_effective_hp_loss']-report['total_terrain_effective_hp_loss']
        for row in report['targets']:
            st = updated[row['target_id']]
            row['hp_after_followup'] = st['hp']
            row['instability_retained_after_followup'] = bool(row['instability_grant'] and st['hp'])
    return updated,report
