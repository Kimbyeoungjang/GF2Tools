"""Opt-in first-child Tusk hypothesis; never infer the missing second formula."""
from fractions import Fraction
from .acid_matrix_ultimate_area import position_areas, footprint_distance

from .receipts import _int, _shape


CAP = 99999


def configure_tusk(cfg, states, *, spatial=False):
    _shape(cfg, ('initial_counter','attack','mode','targets','assume_branch_manhattan_provider_distances' if spatial else 'assume_static_provider_distances',
                 'assume_positive_active_once_after_support_before_death_chain',
                 'assume_counter_per_tick_and_completed_death_burst',
                 'assume_tie_by_target_id','assume_first_child_only','assume_no_other_tusk_effects'))
    if any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
        raise ValueError('터스크 격리 가정 필요')
    mode = cfg['mode']
    if mode not in ('nominal','conditional_hp'):
        raise ValueError('터스크 연구 모드 오류')
    targets = cfg['targets']
    if type(targets) is not list or len(targets)!=len(states):
        raise ValueError('터스크 전체 대상 거리 필요')
    rows = {}
    for row in targets:
        _shape(row, ('target_id',)+(() if spatial else ('distance',))+(('factor_permille',) if mode=='conditional_hp' else ()))
        tid = _int(row['target_id'],1,1000000,'터스크 대상')
        if tid not in states or tid in rows:
            raise ValueError('터스크 대상 중복 또는 미등록')
        if not spatial:
            _int(row['distance'],0,1000000,'터스크 거리')
        if mode=='conditional_hp':
            _int(row['factor_permille'],0,10000,'터스크 피해 배율')
        rows[tid] = dict(row)
    return dict(cfg,initial_counter=_int(cfg['initial_counter'],0,CAP,'터스크 초기 누적'),
                attack=_int(cfg['attack'],1,10**9,'터스크 참조 공격력'),targets=rows)


def count_boundaries(counter, rows):
    """Annotate once per executed origin tick, then each completed FIFO burst."""
    for row in rows:
        causes = []
        if row['nominal_tick_basis'] is not None:
            causes.append(dict(cause='strong_acid_tick',origin=row['target_id']))
        report = row.get('conditional_tick_chain')
        if report is not None:
            causes.extend(dict(cause='toxic_death_burst',origin=b['origin']) for b in report['bursts'])
        counter, receipt = _advance(counter,causes)
        row['tusk_counter'] = receipt
    return counter


def _advance(counter, causes):
    before = counter
    events = []
    for cause in causes:
        after = min(CAP,counter+1)
        events.append(dict(cause,counter_before=counter,counter_after=after))
        counter = after
    return counter,dict(counter_before=before,counter_after=counter,events=events)


def count_action_bursts(counter, leaf, *, count_forced=False):
    def burst_causes(report):
        return [dict(cause='toxic_forced_burst' if b.get('trigger')=='forced' else 'toxic_death_burst',origin=b['origin'])
                for b in report['bursts'] if b.get('trigger')!='forced' or count_forced]
    causes = [c for report in leaf['death_chains'] if 'global_ultimate_phase' not in report for c in burst_causes(report)]
    for action in leaf['actions']:
        global_receipt = action.get('global_ultimate')
        if global_receipt is None:
            continue
        for row in global_receipt['ticks']:
            if row['nominal_tick_basis'] is not None:
                causes.append(dict(cause='strong_acid_tick',origin=row['target_id']))
            if row.get('conditional_tick_chain') is not None:
                causes.extend(burst_causes(row['conditional_tick_chain']))
        if global_receipt['forced_chain'] is not None:
            causes.extend(burst_causes(global_receipt['forced_chain']))
    return _advance(counter,causes)


def apply_tusk(cfg, counter, states, action, hits, *, area_positive=False, position=None):
    """Resolve only one declared first child after a positive own active hit."""
    receipt = dict(counter=counter,child_skill_id=105209081,coefficient_permille=1000+counter*100,
                   hits=[],fired=False,mode=cfg['mode'],actual_activation_confirmed=False,
                   automatic_debuff_grant=False,actual_damage_formula_confirmed=False)
    if action['doll_id']!=1052 or not hits or hits[0]['skill_id']==10520101 or not (hits[0]['predicted_damage'] or area_positive):
        return receipt
    if position is not None:
        caster,tiles = position[0],position_areas(position)
        distances = {tid:footprint_distance((caster,),area) for tid,area in tiles.items()}
        receipt.update(distance_mode='branch_manhattan',caster_tile=list(caster))
    else:
        distances = {tid:r['distance'] for tid,r in cfg['targets'].items()}
    ordered = sorted((d,tid) for tid,d in distances.items() if states[tid]['hp'])[:3]
    receipt['fired'] = bool(ordered)
    basis = Fraction(cfg['attack']*receipt['coefficient_permille'],1000)
    for distance,tid in ordered:
        hit = dict(target_id=tid,distance=distance,nominal_basis=str(basis))
        if cfg['mode']=='conditional_hp':
            factor = cfg['targets'][tid]['factor_permille']
            exact = basis*factor/1000
            damage = int(exact)
            before = states[tid]['hp']
            after = max(0,before-damage)
            states[tid]['hp'] = after
            hit.update(factor_permille=factor,exact_damage_before_floor=str(exact),assumed_damage=damage,
                       hp_before=before,hp_after=after,effective_hp_loss=before-after,overkill=damage-before+after)
        receipt['hits'].append(hit)
    return receipt
