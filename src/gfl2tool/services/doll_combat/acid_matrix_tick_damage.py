"""Explicit conditional strong-acid HP damage at enemy boundaries, not a game formula."""
from fractions import Fraction

from .acid_matrix_death_chain import _chain
from .receipts import _int, _shape


def configure_tick_damage(config):
    _shape(config, ('assume_nominal_times_explicit_factor_floor','assume_no_tick_stability_damage',
                    'assume_simultaneous_tick_hits_then_death_chain','assume_no_other_tick_effects'))
    if any(v is not True for v in config.values()):
        raise ValueError('강산 틱 피해 격리 가정 필요')
    return dict(config)


def validate_tick_targets(event, states=None):
    if 'tick_radius' in event:
        _int(event['tick_radius'],0,254,'강산 틱 연구 반경')
        if states is None:
            raise ValueError('강산 틱 좌표 모드에는 전체 적 목록 필요')
        targets = states.keys()
    else:
        targets = event['tick_target_ids']
    rows = event['tick_damage_factors']
    if type(rows) is not list or len(rows)!=len(targets):
        raise ValueError('강산 틱 대상별 명시 배율 필요')
    seen = set()
    for row in rows:
        _shape(row, ('target_id','factor_permille'))
        tid = _int(row['target_id'],1,1000000,'강산 틱 대상')
        if tid not in targets or tid in seen:
            raise ValueError('강산 틱 배율 대상 중복 또는 불일치')
        seen.add(tid)
        _int(row['factor_permille'],0,10000,'강산 틱 피해 배율')


def resolve_tick_area(event, states, chain):
    """Explicit radius hypothesis, using the same branch-local pair distances."""
    if 'tick_radius' not in event:
        return event
    if chain.get('distance_mode') != 'branch_manhattan':
        raise ValueError('강산 틱 반경에는 분기별 좌표 필요')
    origin = event['target_id']
    distances = {origin:0}
    for row in chain['distances']:
        if row['a']==origin:
            distances[row['b']]=row['distance']
        elif row['b']==origin:
            distances[row['a']]=row['distance']
    targets = sorted(i for i,v in states.items() if v['hp'] and distances[i]<=event['tick_radius'])
    result = dict(event,tick_target_ids=targets,tick_distance_mode='branch_manhattan',
                  actual_tick_radius_confirmed=False,tick_distance_snapshot=distances)
    if 'tick_damage_factors' in event:
        result['tick_damage_factors'] = [r for r in event['tick_damage_factors'] if r['target_id'] in targets]
    return result


def apply_tick_damage(event, basis, states, active, chain, rank, *, action_index=0, source='strong_acid_tick', decisions=None):
    """Apply a complete declared area simultaneously, then replay FIFO bursts."""
    factors = {r['target_id']:r['factor_permille'] for r in event['tick_damage_factors']}
    hits, deaths = [], []
    marker = dict(turn=event['before_turn'],action_index=action_index,boundary_id=event['boundary_id'],
                  tick_origin=event['target_id'],source=source)
    if basis is not None:
        for tid in sorted(event['tick_target_ids']):
            before = states[tid]['hp']
            if not before:
                continue
            exact = Fraction(basis)*factors[tid]/1000
            damage = int(exact)
            after = max(0,before-damage)
            states[tid]['hp'] = after
            hits.append(dict(target_id=tid,hp_before=before,hp_after=after,assumed_damage=damage,
                             exact_damage_before_floor=str(exact),factor_permille=factors[tid],
                             effective_hp_loss=before-after,overkill=damage-before+after))
            if not after:
                deaths.append(dict(marker,target_id=tid))
    report = None
    if deaths:
        seeds = [d['target_id'] for d in deaths]
        synthetic = dict(final_targets=states,observed_deaths=[dict(target_id=i,
            cause=dict(turn=marker['turn'],action_index=action_index),linked_death_burst_occurrence=None) for i in seeds])
        report = _chain(dict(chain,active_toxic_ids=sorted(active)),synthetic,(marker['turn'],action_index),rank,allow_unused=True,decisions=decisions,phase=f"{source}_death_{event['boundary_id']}_{event['target_id']}")
        for burst in report['bursts']:
            for hit in burst['hits']:
                tid = hit['target_id']
                states[tid]['hp'] = hit['hp_after']
                if not hit['hp_after']:
                    deaths.append(dict(marker,target_id=tid,source=source+'_death_burst',death_burst_origin=burst['origin']))
            for tid in burst['targets']:
                active[tid]=2
        retained = {tid:active[tid] for tid in report['projected_active_toxic_ids']}
        active.clear()
        active.update(retained)
        report['projected_death_seeds'] = report.pop('observed_death_seeds')
        report['queue_order'] = 'projected_seed_order_then_target_id_fifo'
        report.update(marker)
    return dict(conditional_tick_hits=hits,conditional_tick_deaths=deaths,conditional_tick_chain=report,
                conditional_tick_complete=report is None or report['complete'],conditional_hp_damage_applied=bool(hits))


def attach_tick_totals(leaf, receipts):
    """Attach deterministic boundary prefix once, after action-only triggers."""
    deaths, chains = [], []
    for row in receipts:
        hits = list(row.get('conditional_tick_hits',()))
        deaths.extend(row.get('conditional_tick_deaths',()))
        report = row.get('conditional_tick_chain')
        if report is not None:
            chains.append(report)
            hits.extend(h for burst in report['bursts'] for h in burst['hits'])
        for hit in hits:
            leaf['predicted_damage'] += hit['assumed_damage']
            leaf['effective_hp_loss'] += hit['effective_hp_loss']
            leaf['overkill'] += hit['overkill']
    leaf['projected_deaths'] = deaths+leaf['projected_deaths']
    leaf['death_chains'] = chains+leaf['death_chains']


def path_tick_boundaries(path):
    return [e for a in path['actions'] for e in a.get('strong_acid',{}).get('preceding_boundaries',[])] + path.get('terminal_strong_acid_boundaries',[])
