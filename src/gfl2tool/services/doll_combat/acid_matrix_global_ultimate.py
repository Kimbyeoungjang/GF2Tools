"""Opt-in rank-six field activation, distinct from enemy action boundaries."""
from fractions import Fraction

from .acid_matrix_death_chain import _chain, death_chain_snapshot
from .acid_matrix_tick_damage import apply_tick_damage, validate_tick_targets, resolve_tick_area
from .receipts import _int, _shape


GLOBAL_ULTS = frozenset((10520403,10520413))


def configure_global_ultimate(cfg, states, rank, candidates, *, spatial=False):
    _shape(cfg, ('attack','tick_areas','assume_after_action_grants','assume_snapshot_origins',
                 'assume_ticks_then_forced_id_order','assume_explicit_factors_floor',
                 'assume_no_enemy_action_or_duration_step','assume_no_other_global_effects'))
    if rank!=6 or not candidates & GLOBAL_ULTS or any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
        raise ValueError('6돌 결전기 필드 발동 격리 가정 필요')
    rows = cfg['tick_areas']
    if type(rows) is not list or len(rows)!=len(states):
        raise ValueError('전체 강산 발동 중심별 범위 필요')
    areas = {}
    for row in rows:
        radius = isinstance(row,dict) and 'tick_radius' in row
        if radius and not spatial:
            raise ValueError('필드 강산 틱 반경에는 좌표 모드 필요')
        _shape(row, ('target_id','tick_radius' if radius else 'tick_target_ids','tick_damage_factors'))
        tid = _int(row['target_id'],1,1000000,'강산 중심')
        ids = list(states) if radius else row['tick_target_ids']
        if tid not in states or tid in areas or type(ids) is not list or any(type(i) is not int or i not in states for i in ids) or len(ids)!=len(set(ids)):
            raise ValueError('필드 강산 중심/범위 중복 또는 미등록')
        validate_tick_targets(row,states if radius else None)
        areas[tid] = dict(row)
    return dict(attack=_int(cfg['attack'],1,10**9,'필드 강산 참조 공격력'),tick_areas=areas)


def apply_global_ultimate(cfg, cast, leaf, acid, chain, tick_bonus, *, decisions=None):
    """After ordinary action grants; snapshot eligible origins, not enemy turns."""
    action = leaf['actions'][0]
    if not leaf['complete'] or action['skill_id'] not in GLOBAL_ULTS:
        return acid
    states = leaf['projected_targets']
    active = dict(leaf['projected_toxic_durations'])
    current = dict(acid)
    origins = sorted(i for i in current if states[i]['hp'])
    forced = sorted(i for i in active if states[i]['hp'])
    receipt = dict(acid_origin_ids=origins,toxic_origin_ids=forced,ticks=[],forced_chain=None,
                   order='post_action_grants_snapshot_ticks_then_forced_id_order',
                   actual_activation_confirmed=False,actual_damage_formula_confirmed=False,
                   enemy_action_end=False,duration_step=False,complete=True)
    action['global_ultimate'] = receipt
    action['toxic_cast']['global_rank6_activation_included'] = True
    boundary = action['turn'],action['action_index']

    def record_hits(hits):
        for hit in hits:
            leaf['predicted_damage'] += hit['assumed_damage']
            leaf['effective_hp_loss'] += hit['effective_hp_loss']
            leaf['overkill'] += hit['overkill']

    def block(report):
        receipt['complete'] = False
        leaf.update(complete=False,completed_actions=0,blocking=dict(reason='unresolved_global_ultimate_death_critical',detail=report['blocking']) if report.get('blocking') else dict(reason='missing_global_ultimate_burst_damage',missing=report['missing_damage']))
        action.update(complete=False,blocking=leaf['blocking'])

    for origin in origins:
        if not states[origin]['hp']:
            receipt['ticks'].append(dict(target_id=origin,status='target_dead',nominal_tick_basis=None))
            continue
        stacks,duration = current[origin]
        basis = str(Fraction(cfg['attack']*(120+tick_bonus)*stacks,1000))
        event = dict(cfg['tick_areas'][origin],before_turn=boundary[0],boundary_id=origin)
        event = resolve_tick_area(event,states,chain)
        row = dict(target_id=origin,status='conditional_tick',stacks=stacks,duration=duration,
                   nominal_tick_basis=basis,leap_tick_bonus_permille_per_stack=tick_bonus)
        if 'tick_radius' in event:
            row.update({k:event[k] for k in ('tick_radius','tick_target_ids','tick_distance_mode','tick_distance_snapshot','actual_tick_radius_confirmed')})
        row.update(apply_tick_damage(event,basis,states,active,death_chain_snapshot(chain,current,'global_ultimate_tick'),6,action_index=boundary[1],source='global_ultimate_tick',decisions=decisions))
        receipt['ticks'].append(row)
        record_hits(row['conditional_tick_hits'])
        leaf['projected_deaths'].extend(row['conditional_tick_deaths'])
        report = row['conditional_tick_chain']
        if report is not None:
            report['global_ultimate_phase'] = 'tick'
            leaf['death_chains'].append(report)
            record_hits(h for burst in report['bursts'] for h in burst['hits'])
            if not report['complete']:
                block(report)
                break
    if receipt['complete'] and forced:
        synthetic = dict(final_targets=states,observed_deaths=[])
        report = _chain(dict(chain,active_toxic_ids=sorted(i for i in active if states[i]['hp'])),synthetic,boundary,6,
                        allow_unused=True,forced_origins=forced,forced_damage=cast['forced_damage'],decisions=decisions,phase='global_ultimate_forced_death')
        report['projected_death_seeds'] = report.pop('observed_death_seeds')
        report.update(turn=boundary[0],action_index=boundary[1],global_ultimate_phase='forced')
        receipt['forced_chain'] = report
        leaf['death_chains'].append(report)
        for burst in report['bursts']:
            record_hits(burst['hits'])
            for hit in burst['hits']:
                tid = hit['target_id']
                states[tid]['hp'] = hit['hp_after']
                if not hit['hp_after']:
                    leaf['projected_deaths'].append(dict(target_id=tid,turn=boundary[0],action_index=boundary[1],
                        source='global_ultimate_burst',death_burst_origin=burst['origin']))
            for tid in burst['targets']:
                active[tid]=2
        active = {i:active[i] for i in report['projected_active_toxic_ids']}
        if not report['complete']:
            block(report)
    leaf['projected_toxic_durations'] = {i:d for i,d in active.items() if states[i]['hp']}
    leaf['projected_active_toxic_ids'] = sorted(leaf['projected_toxic_durations'])
    return {i:v for i,v in current.items() if states[i]['hp']}


def global_ultimate_totals(path):
    receipts = [a['global_ultimate'] for a in path['actions'] if 'global_ultimate' in a]
    rows = [r for e in receipts for r in e['ticks'] if r['nominal_tick_basis'] is not None]
    bursts = [b for e in receipts if e['forced_chain'] is not None for b in e['forced_chain']['bursts'] if b.get('trigger')=='forced']
    hits = [h for r in rows for h in r['conditional_tick_hits']]
    return dict(casts=len(receipts),ticks=len(rows),nominal_tick_basis=sum((Fraction(r['nominal_tick_basis']) for r in rows),Fraction(0)),
                forced_bursts=len(bursts),forced_burst_damage=sum(h['assumed_damage'] for b in bursts for h in b['hits']),
                **{k:sum(h[k] for h in hits) for k in ('assumed_damage','effective_hp_loss','overkill')})
