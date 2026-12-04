"""Shared explicitly conditional death-chain replay."""
from collections import deque
from itertools import combinations

from .acid_schedule_vitals import LIMIT
from .acid_matrix_ultimate_area import position_areas, footprint_distance
from .receipts import _bool, _int, _shape
from .mechty_grenade_formula import (_evaluate, apply_strong_acid_defense,
    apply_support_enemy_defense, apply_grenade_vulnerability, resolve_formula_hit)


def _boundary(row):
    return row['turn'], row['action_index']


def spatial_chain_config(chain, position):
    """All pairs from branch-local tiles, including vacated death origins."""
    tiles = position_areas(position)
    rows = [dict(a=a,b=b,distance=footprint_distance(tiles[a],tiles[b]))
            for a,b in combinations(sorted(tiles),2)]
    return dict(chain,distances=rows,distance_mode='branch_manhattan')


def normalize_death_snapshot_mode(chain):
    """Expand a named snapshot mode without mutating the supplied chain."""
    if not isinstance(chain, dict):
        return chain
    formula = chain.get('formula')
    opts = formula.get('dynamic_target') if isinstance(formula,dict) else None
    if not isinstance(opts,dict) or 'snapshot_mode' not in opts:
        return chain
    direct = 'assume_direct_occurrence_snapshot'
    grenade = 'assume_grenade_occurrence_snapshot'
    modes = {'boundary': (), 'direct': (direct,), 'grenade': (grenade,), 'both': (direct,grenade)}
    mode = opts['snapshot_mode']
    if type(mode) is not str or mode not in modes or direct in opts or grenade in opts:
        raise ValueError('사망 폭발 스냅샷 모드 중복 또는 오류')
    normalized = {k:v for k,v in opts.items() if k != 'snapshot_mode'}
    normalized.update({k:True for k in modes[mode]})
    return dict(chain,formula=dict(formula,dynamic_target=normalized))


def _burst_formula(spec, states, rank):
    """Static effective operands per target and break state, not inferred buffs."""
    _shape(spec, ('rows','assume_community_formula','assume_static_effective_operands','assume_per_hit_ceiling') + tuple(k for k in ('dynamic_target','assume_independent_death_hits') if isinstance(spec,dict) and k in spec))
    if 'dynamic_target' in spec:
        opts = spec['dynamic_target']
        _shape(opts, ('defense_mode','assume_base_defense_excludes_strong_acid','assume_boundary_snapshot') + tuple(k for k in ('assume_base_defense_excludes_enemy_buffs','assume_base_excludes_341101_separate_factor','assume_grenade_occurrence_snapshot','assume_direct_occurrence_snapshot') if isinstance(opts,dict) and k in opts))
        if opts['defense_mode'] not in ('per_stack_percent','single_percent') or any(v is not True for k,v in opts.items() if k.startswith('assume_')):
            raise ValueError('사망 폭발 동적 대상 보정 가정 필요')
    if any(spec[k] is not True for k in spec if k.startswith('assume_')):
        raise ValueError('사망 폭발 공식 연구 가정 필요')
    rows = spec['rows']
    if type(rows) is not list or len(rows)!=len(states):
        raise ValueError('사망 폭발 전체 대상 공식 입력 필요')
    out = {}
    for row in rows:
        _shape(row, ('target_id','unbroken','broken'))
        tid = _int(row['target_id'],1,1000000,'사망 폭발 대상')
        if tid not in states or tid in out:
            raise ValueError('사망 폭발 대상 중복 또는 미등록')
        out[tid] = {}
        for field in ('unbroken','broken'):
            raw = row[field]
            if isinstance(raw,dict) and 'crit_rate_percent' in raw and not spec.get('assume_independent_death_hits'):
                raise ValueError('사망 폭발은 명시 치명타 결정 필요')
            out[tid][field] = _evaluate(raw,coefficient=800 if rank>=5 else 600,
                coefficient_source='RC322_reviewed_death_burst_literal')
    if bool(spec.get('assume_independent_death_hits')) != any('critical_probability' in v for row in out.values() for v in row.values()):
        raise ValueError('사망 폭발 독립 치명타 가정/확률 입력 불일치')
    return out


def death_chain_snapshot(chain, acid, phase):
    """Attach a fresh boundary-local strong-acid ledger, not user input."""
    if chain is None or 'dynamic_target' not in chain.get('formula',{}):
        return chain
    return dict(chain,death_formula_snapshot=dict(counts={i:v[0] for i,v in acid.items()},phase=phase))


def grenade_death_snapshot(chain, counts, states, *, intra_acid):
    """Use completed grenade/support grants, without committing the ledger."""
    chain = normalize_death_snapshot_mode(chain)
    opts = chain.get('formula', {}).get('dynamic_target', {})
    if not opts.get('assume_grenade_occurrence_snapshot'):
        return chain
    if not intra_acid or counts is None:
        raise ValueError('유탄 사망 폭발 즉시 보정에 타격별 강산 원장 필요')
    return dict(chain, death_formula_snapshot=dict(
        counts={tid:n for tid,n in counts.items() if states[tid]['hp'] and n},
        phase='after_grenade_and_support_grants'))


def _dynamic_receipt(receipt, opts, snapshot, tid, state, rank):
    if snapshot is None:
        raise ValueError('사망 폭발 동적 보정에 강산 경계 원장 필요')
    if opts.get('assume_base_defense_excludes_enemy_buffs'):
        if 'enemy_buffs' not in state:
            raise ValueError('사망 폭발 적 방어 버프 원장 필요')
        receipt = apply_support_enemy_defense(receipt,sum(b[2] for b in state['enemy_buffs']))
        receipt['enemy_buff_defense']['snapshot'] = snapshot['phase']
    receipt = apply_strong_acid_defense(receipt,snapshot['counts'].get(tid,0),rank,opts['defense_mode'])
    receipt['strong_acid_defense']['snapshot'] = snapshot['phase']
    if opts.get('assume_base_excludes_341101_separate_factor'):
        if 'mechty_key_debuffs' not in state:
            raise ValueError('사망 폭발 산성 방어 디버프 원장 필요')
        if dict(state['mechty_key_debuffs']).get(341101,0)>0:
            receipt = apply_grenade_vulnerability(receipt)
    receipt['death_formula_snapshot'] = snapshot['phase']
    return receipt


def _chain(config, vitals, boundary, rank, *, allow_unused=False, forced_origins=(), forced_damage=(), decisions=None, phase='death_chain'):
    config = normalize_death_snapshot_mode(config)
    spatial = config.get('distance_mode')=='branch_manhattan'
    _shape(config, ('provider_alive','active_toxic_ids','distances','damage','spread_order') + (('distance_mode',) if spatial else ()) + (('formula',) if 'formula' in config else ()) + (('death_formula_snapshot',) if 'death_formula_snapshot' in config else ()))
    alive = _bool(config['provider_alive'])
    order = config['spread_order']
    if order not in ('spread_before_damage','spread_after_damage'):
        raise ValueError('명시적 사망 전파 순서 가설 필요')
    states = vitals['final_targets']
    hp = {i:s['hp'] for i,s in states.items()}
    seeds = [d['target_id'] for d in vitals['observed_deaths'] if
             _boundary(d['cause'])==boundary and d['linked_death_burst_occurrence'] is None]
    # Older unlinked deaths cannot be revived into the queue at this checkpoint.
    eligible = {i for i,v in hp.items() if v>0}|set(seeds)
    ids = config['active_toxic_ids']
    if type(ids) is not list or any(type(i) is not int or i not in eligible for i in ids) or len(set(ids))!=len(ids) or (ids and not alive):
        raise ValueError('생존 부여자 및 경계 독성 침투 활성 대상 필요')
    toxic = set(ids)
    distances = config['distances']
    if type(distances) is not list or len(distances)!=len(hp)*(len(hp)-1)//2:
        raise ValueError('전체 적 쌍의 거리 필요')
    geo = {}
    for row in distances:
        _shape(row, ('a','b','distance'))
        a,b = (_int(row[k],1,1000000,'거리 대상') for k in ('a','b'))
        key = tuple(sorted((a,b)))
        if a==b or a not in hp or b not in hp or key in geo:
            raise ValueError('거리 대상 중복 또는 미등록')
        geo[key] = _int(row['distance'],0 if spatial else 1,1000000,'대상 간 거리')
    if set(geo)!=set(combinations(sorted(hp),2)):
        raise ValueError('전체 적 쌍의 거리 필요')
    values = config['damage']
    if type(values) is not list or len(values)>len(hp)*(len(hp)-1):
        raise ValueError('폭발별 명시적 피해 목록 필요')
    damages = {}
    for row in values:
        _shape(row, ('origin','target_id','damage'))
        a,b = (_int(row[k],1,1000000,'폭발 대상') for k in ('origin','target_id'))
        if a==b or a not in hp or b not in hp or (a,b) in damages:
            raise ValueError('폭발 피해 대상 중복 또는 미등록')
        damages[a,b] = _int(row['damage'],0,LIMIT,'가정 체력 피해')
    formula = None
    if 'formula' in config:
        if values:
            raise ValueError('사망 폭발 공식과 명시 피해 동시 입력 불가')
        formula = _burst_formula(config['formula'],states,rank)
    dynamic = config.get('formula',{}).get('dynamic_target')
    radius = 4 if rank>=5 else 3
    queue = deque((i,None,'death') for i in seeds if i in toxic)
    forced = deque(forced_origins)
    forced_values = {(r['origin'],r['target_id']):r['damage'] for r in forced_damage}
    bursts, missing, used, triggered = [], [], set(), set()
    blocking = None
    while queue or forced:
        if not queue:
            origin = forced.popleft()
            if not hp[origin] or origin not in toxic:
                continue
            queue.append((origin,None,'forced'))
        origin,parent,trigger = queue[0]
        targets = sorted(i for i,h in hp.items() if h>0 and
                         (i==origin or geo[tuple(sorted((origin,i)))]<=radius))
        values = forced_values if trigger=='forced' else damages
        formula_hit = formula is not None and trigger=='death'
        missing = [] if formula_hit else [dict(origin=origin,target_id=i) for i in targets if (origin,i) not in values]
        if missing and trigger=='forced':
            for row in missing:
                row['trigger']='forced'
        if missing:
            break  # Atomic burst: no partial application of a multi-target event.
        # Resolve every hit before mutating the burst (including toxic spread).
        resolved = {}
        if formula_hit:
            for i in targets:
                broken = states[i]['broken']
                receipt = formula[i]['broken' if broken else 'unbroken']
                if dynamic is not None:
                    receipt = _dynamic_receipt(receipt,dynamic,config.get('death_formula_snapshot'),i,states[i],rank)
                receipt, blocking = resolve_formula_hit(receipt,decisions,boundary,len(bursts)+1,i,origin,broken,namespace=phase)
                if blocking is not None:
                    break
                resolved[i] = receipt
            if blocking is not None:
                break
        queue.popleft()
        if (origin,trigger) in triggered:
            raise ValueError('사망 폭발 중복 생성')
        triggered.add((origin,trigger))
        if trigger=='death':
            toxic.discard(origin)
        if order=='spread_before_damage':
            toxic.update(targets)
        hits = []
        for i in targets:
            before = hp[i]
            receipt = resolved.get(i)
            damage = receipt['damage'] if formula_hit else values[origin,i]
            if trigger=='death' and not formula_hit:
                used.add((origin,i))
            hp[i] = max(0,before-damage)
            hits.append(dict(target_id=i,hp_before=before,hp_after=hp[i],assumed_damage=damage,
                             effective_hp_loss=before-hp[i],overkill=max(0,damage-before)))
            if formula_hit:
                hits[-1]['formula_receipt'] = receipt
            if not hp[i] and i in toxic:
                queue.append((i,origin,'death'))
        if order=='spread_after_damage':
            toxic.update(i for i in targets if hp[i]>0)
        bursts.append(dict(origin=origin,parent_origin=parent,targets=targets,hits=hits))
        if trigger=='forced':
            bursts[-1]['trigger'] = trigger
    unused = sorted(set(damages)-used)
    return dict(scope='conditional_death_chain_preview_only', rank=rank,radius=radius,
                **(dict(damage_mode='community_formula_boundary_target_modifiers' if dynamic is not None else 'community_formula_static_effective_operands',actual_formula_confirmed=False) if formula is not None else {}),
                nominal_coefficient_permille=800 if rank>=5 else 600, spread_order=order,
                **(dict(distance_mode='branch_manhattan',distance_snapshot=distances) if spatial else {}),
                queue_order='observed_seed_order_then_target_id_fifo',observed_death_seeds=seeds,
                initially_eligible_seeds=[i for i in seeds if i in ids],bursts=bursts,
                **(dict(independent_death_hits_assumed=True,actual_critical_distribution_confirmed=False) if config.get('formula',{}).get('assume_independent_death_hits') else {}),
                **(dict(blocking=blocking) if blocking is not None else {}),
                missing_damage=missing,pending_origins=[i for i,_,_ in queue]+list(forced),
                unused_damage=[dict(origin=a,target_id=b) for a,b in unused],
                projected_hp=hp,projected_active_toxic_ids=sorted(i for i in toxic if hp[i]>0),
                complete=not queue and not forced and (allow_unused or not unused), actual_activation_confirmed=False,
                actual_damage_predicted=False, stability_transition_inferred=False)

