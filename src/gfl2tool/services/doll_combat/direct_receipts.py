"""Rank-bound partial command receipts. Never infer actual targets or full skill execution."""
from decimal import Decimal, localcontext
from ..combat_formula_research import _number
from .receipts import _shape, _int, _events

SCALED = {'attack_coefficient', 'heal_nominal', 'fixed_damage_nominal'}


def direct_receipts(module, allowed, state, rank):
    _shape(state, ('skill_id', 'receipts'))
    sid = state['skill_id']
    if type(sid) is not int or sid not in allowed or sid not in getattr(module, 'DIRECT_RECEIPTS', {}):
        raise ValueError('현재 돌파의 검토된 직접 명령 필요')
    rules = {j: (kind, basis, value) for kind, basis, value, j in module.DIRECT_RECEIPTS[sid]}
    receipts = state['receipts']
    if not isinstance(receipts, list) or not 1 <= len(receipts) <= len(rules):
        raise ValueError('확인된 명령 1개 이상 필요')
    seen = set()
    result = []
    for row in receipts:
        _shape(row, ('command_index', 'target_ids', 'basis_value'))
        j = row['command_index']
        if type(j) is not int or j not in rules or j in seen:
            raise ValueError('직접 명령 번호 불일치 또는 중복')
        seen.add(j)
        kind, basis, value = rules[j]
        targets = row['target_ids']
        if not isinstance(targets, list) or not 1 <= len(targets) <= 64 or any(type(t) is not int or not 1 <= t <= 1000000 for t in targets) or len(set(targets)) != len(targets):
            raise ValueError('실제 수신 대상 ID 1~64개, 중복 금지')
        with localcontext() as ctx:
            ctx.prec = 256
            if kind in SCALED:
                source = _number(row['basis_value'], '확인된 효과 기준 능력치')
                if not 0 <= source <= 1000000000:
                    raise ValueError('효과 기준 능력치 범위 오류')
                nominal = source * Decimal(value) / 1000
                ratio = Decimal(value) / 1000
            else:
                if row['basis_value'] is not None:
                    raise ValueError('점수/개수 명령에 능력치 입력 금지')
                nominal, ratio = value, None
            result.append(dict(command_index=j, kind=kind, basis=basis, raw_value=value, multiplier=ratio,
                               targets=[dict(target_id=t, nominal_value=nominal) for t in targets]))
    return dict(skill_id=sid, components=result, omitted_command_indices=sorted(set(rules)-seen),
                scope='partial nominal values only; attack is pre-defense/pre-crit raw coefficient, stability is raw argument not final damage, recovery/cleanse not actual applied amount; no repeat, target selection, buff effects, rounding or total damage inference')


def affine_receipts(module, allowed, state, rank):
    _shape(state, ('skill_id', 'source_buff_counts'))
    sid = state['skill_id']
    if type(sid) is not int or sid not in allowed or sid not in getattr(module, 'AFFINE_RECEIPTS', {}):
        raise ValueError('현재 돌파의 검토된 계산식 필요')
    rules = module.AFFINE_RECEIPTS[sid]
    counts = state['source_buff_counts']
    _shape(counts, {str(row[2]) for row in rules})
    result = []
    for kind, formula, buff, base, step in rules:
        n = _int(counts[str(buff)], 0, 64, '확인된 원본 인자 값')
        raw = base + step*n
        result.append(dict(kind=kind, formula_id=formula, source_buff_id=buff, confirmed_raw_input=n,
                           raw_value=raw, multiplier=Decimal(raw)/1000 if kind=='attack_coefficient' else None))
    return dict(skill_id=sid, components=result,
                scope='raw affine arithmetic only; caller confirms actual source input; no inferred acquisition, stack cap, display equivalence at nonzero input, timing or final damage')


def summon_replay(module, allowed, state, rank):
    _shape(state, ('initial_points', 'point_cap', 'initial_summon_present', 'events'))
    rule = module.SUMMON_REPLAY
    cap = _int(state['point_cap'], 1, 64, '확인된 지수 상한')
    points = _int(state['initial_points'], 0, cap, '초기 지수')
    if type(state['initial_summon_present']) is not bool:
        raise ValueError('소환물 존재 확인 필요')
    present = state['initial_summon_present']
    candidates = set(rule) & allowed
    if len(candidates) != 1:
        raise ValueError('현재 돌파의 소환 스킬 참조 불명확')
    sid = next(iter(candidates))
    gain, upkeep = rule[sid]
    rounds = 0
    traces = []
    for row in _events(state['events']):
        kind = row.get('event')
        before, old = points, present
        nominal = spent = overflow = 0
        if kind == 'confirmed_summon':
            _shape(row, ('event','occurrence','skill_id'))
            if type(row['skill_id']) is not int or row['skill_id'] != sid or present:
                raise ValueError('소환물 중복 또는 현재 돌파 스킬 불일치')
            present = True
            nominal = gain
        elif kind == 'confirmed_round_end':
            _shape(row, ('event','occurrence','round','observed_remaining_if_shortfall'))
            rounds = _int(row['round'], rounds+1, 1000000, '확인된 전체턴 번호')
            observed = row['observed_remaining_if_shortfall']
            if present and points < upkeep:
                # Source display states despawn on shortfall, but not the partial debit.
                points = _int(observed, 0, points, '부족 시 실제 남은 지수 관측값')
                spent = before-points
                present = False
            else:
                if observed is not None:
                    raise ValueError('부족하지 않은 전체턴에 부족 관측값 입력 금지')
                spent = upkeep if present else 0
                points -= spent
        elif kind == 'confirmed_summon_removed':
            _shape(row, ('event','occurrence'))
            if not present:
                raise ValueError('존재하지 않는 소환물 제거')
            present = False
        elif kind == 'confirmed_external_gain':
            _shape(row, ('event','occurrence','points'))
            nominal = _int(row['points'], 0, 64, '별도 확인 획득량')
        else:
            raise ValueError('검토되지 않은 소환 이벤트')
        overflow = max(0, points+nominal-cap)
        points = min(cap, points+nominal)
        traces.append(dict(event=kind, occurrence=row['occurrence'], points_before=before, points_after=points,
                           summon_before=old, summon_after=present, nominal_gain=nominal, spent=spent, overflow=overflow))
    return dict(skill_id=sid, points=points, summon_present=present, upkeep=upkeep, events=traces,
                scope='confirmed Persona lifecycle and displayed gain/upkeep only; no automatic attack, summon cooldown, other gains or shortfall debit inference')
