"""Reviewed Field4 arithmetic and exact-checkpoint record observations.

No conversion from predicted/actual HP loss to Currenthurtrecord, no assumed
scope, reset, accumulation, trigger, rank activation, or damage scoring.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
from ..combat_formula_research import _number
from ..combat_key_effects import REVISION
from .receipts import _int, _shape
from .registry import BY_DOLL

RECORD_FORMULAS = {fid: (did, *spec) for did,module in BY_DOLL.items()
                   for fid,spec in getattr(module,'REVIEWED_RECORD_FORMULAS',{}).items()}
RECORD_TOKENS = frozenset(token for spec in RECORD_FORMULAS.values() for token in spec[3])


def record_formula_references(doll_id):
    return [dict(formula_id=fid, expression=expr, field3=list(f3), field4=list(f4), field7=list(f7),
                 output_unit=unit, command_reference_found=known, runtime_binding_confirmed=False,
                 activation_confirmed=False, damage_scoring=False)
            for fid,(did,expr,f3,f4,f7,unit,mode,known) in RECORD_FORMULAS.items() if did==doll_id]


def calculate_record_formula(*, revision, doll_id, rank, formula_id, operands, confirmed):
    if revision != REVISION or type(doll_id) is not int or type(formula_id) is not int or confirmed is not True:
        raise ValueError('원본 리비전, 인형/수식 ID 및 명시적 기록 확인 필요')
    _int(rank,0,6,'돌파')
    if formula_id not in RECORD_FORMULAS or RECORD_FORMULAS[formula_id][0]!=doll_id:
        raise ValueError('검토된 기록 수식 소유 인형 불일치')
    _,expr,f3,f4,f7,unit,mode,known = RECORD_FORMULAS[formula_id]
    _shape(operands,f3+f4+f7)
    values = {k: _number(operands[k],k) for k in f3+f4}
    if any(v<0 for v in values.values()):
        raise ValueError('음수 피해 기록 또는 능력치 금지')
    for k in f7:
        # Deliberately a research input bound, not a proven in-game stack cap.
        values[k] = _int(operands[k],0,9999,'명시 참조 카운트')
    a = [Fraction(values[k]) for k in f3+f4+f7]
    op,*p = mode
    if op=='linear':
        result = sum((x*c for x,c in zip(a,p,strict=True)),Fraction(0))
    elif op=='ratio':
        if a[1]<=0:
            raise ValueError('최대 피해 기록은 양수 필요')
        result = min(Fraction(p[1]),a[0]*p[0]/a[1])
    elif op=='record_reduction':
        result = -a[0]*min(Fraction(1,2),a[1]/10)
    elif op=='fraction':
        result = a[0]*Fraction(*p)
    else:
        raise ValueError('미검토 피해 기록 산식')
    with localcontext() as ctx:
        ctx.prec=256
        raw=Decimal(result.numerator)/Decimal(result.denominator)
    return dict(revision=revision,doll_id=doll_id,rank=rank,formula_id=formula_id,expression=expr,
                field3=list(f3),field4=list(f4),field7=list(f7),operands=values,output_unit=unit,
                raw_result=raw,exact_raw_fraction=str(result),decimal_approximate=Fraction(raw)!=result,
                command_reference_found=known,activation_confirmed=False,legal_state_confirmed=False,
                runtime_binding_confirmed=False,damage_scoring=False,
                scope='Explicit raw Field4 operand arithmetic; record scope, update/reset and final damage not inferred.')


def _record_delta_comparison(row, revision, roster, uid, n, before, amount):
    spec = row['formula_comparison']
    _shape(spec, ('formula_id', 'other_operands', 'confirmed_mapping'))
    fid = _int(spec['formula_id'], 1, 10**12, '기록 소비 수식')
    operations = {10630905: 'reset', 106307121: 'consume'}
    if (not n or spec['confirmed_mapping'] is not True or fid not in operations
            or row['operation'] != operations[fid] or row['token'] != '1:Currenthurtrecord'
            or roster.get(uid, {}).get('doll_id') != 1063 or before is None):
        raise ValueError('웰로드 동일 기록의 소비/초기화 수식 연결 확인 필요')
    _, _, f3, f4, f7, *_ = RECORD_FORMULAS[fid]
    _shape(spec['other_operands'], f3+f7)
    operands = dict(spec['other_operands'], **{f4[0]:before})
    calculated = calculate_record_formula(revision=revision, doll_id=1063, rank=roster[uid]['rank'],
                                          formula_id=fid, operands=operands, confirmed=True)
    exact = Fraction(calculated['exact_raw_fraction'])
    observed = -Fraction(amount)
    return dict(formula_id=fid, operands=calculated['operands'], exact_calculated_delta=str(exact),
                exact_observed_delta=str(observed), observed_minus_calculated=str(observed-exact),
                exact_match=observed==exact, activation_confirmed=False, runtime_binding_confirmed=False)


def calculate_record_queries(*, revision, members, timeline, observations, queries, confirmed, transitions=None, heal_overflow_links=None, hit_record_links=None, replay_trace=None, named_transitions=None):
    """Read caller-observed records at validated replay checkpoints only.

    `timeline` is provided by the replay, not by a second caller-side clock.
    All Field4 operands of a query use one explicitly identified record scope.
    Non-Field4 values remain explicit, not reconstructed from damage forecasts.
    """
    if confirmed is not True or revision!=REVISION:
        raise ValueError('명시적 피해 기록 확인 필요')
    roster={m['unit_id']:m for m in members}
    allowed={0,*timeline}
    if type(observations) is not list or not 0<=len(observations)<=256 or (not observations and transitions is None and heal_overflow_links is None and hit_record_links is None and named_transitions is None):
        raise ValueError('피해 기록 관측 1~256개 필요')
    indexed={}
    def identity(row):
        n=_int(row['after_occurrence'],0,1000000,'피해 기록 시점')
        if n not in allowed:
            raise ValueError('실제 전투 발생 시점 필요')
        uid=_int(row['record_unit_id'],1,1000000,'관측 기록 유닛')
        rid=_int(row['record_scope_id'],1,10**12,'관측 기록 범위 ID')
        return n,uid,rid
    for row in observations:
        _shape(row,('after_occurrence','record_unit_id','record_scope_id','token','value'))
        token=row['token']
        if type(token) is not str or token not in RECORD_TOKENS:
            raise ValueError('미검토 피해 기록 토큰')
        key=(*identity(row),token)
        if key in indexed:
            raise ValueError('동일 시점 피해 기록 중복')
        val=_number(row['value'],token)
        if val<0:
            raise ValueError('음수 피해 기록 금지')
        indexed[key]=val
    overflow_sources = {}
    if heal_overflow_links is not None:
        if type(heal_overflow_links) is not list or not 1 <= len(heal_overflow_links) <= 256 or replay_trace is None:
            raise ValueError('회복 관측 연결 1~256개 및 재생 원장 필요')
        heals = {r['occurrence']: r for r in replay_trace if r['event'] in ('team_heal', 'ally_heal_overflow_observed')}
        linked_targets = set()
        for link in heal_overflow_links:
            _shape(link, ('after_occurrence', 'record_unit_id', 'record_scope_id', 'confirmed_mapping'))
            n, uid, rid = identity(link)
            event = heals.get(n)
            change = next((c for c in event['observed_changes'] if c['target_id'] == uid), None) if event else None
            if (link['confirmed_mapping'] is not True or change is None or 'derived_hp_overflow' not in change
                    or (n, uid) in linked_targets):
                raise ValueError('동일 회복 사건의 상한 전 관측 및 기록 연결 확인 필요')
            key = (n, uid, rid, '2:ReceiverGetHpOverflow')
            if key in indexed:
                raise ValueError('동일 초과 회복 기록 중복')
            linked_targets.add((n, uid))
            indexed[key] = _number(change['derived_hp_overflow'], '초과 회복량')
            overflow_sources[key] = event['unit_id']
    hit_sources = {}
    if hit_record_links is not None:
        if type(hit_record_links) is not list or not 1 <= len(hit_record_links) <= 256 or replay_trace is None:
            raise ValueError('피해 관측 연결 1~256개 및 재생 원장 필요')
        hits = {r['occurrence']: r for r in replay_trace if r['event'] == 'enemy_hit_observed'}
        linked_hits = set()
        for link in hit_record_links:
            _shape(link, ('after_occurrence', 'record_unit_id', 'record_scope_id', 'token', 'basis', 'confirmed_mapping'))
            n, uid, rid = identity(link)
            event = hits.get(n)
            token, basis = link['token'], link['basis']
            if (link['confirmed_mapping'] is not True or event is None or 'derived_damage_overflow' not in event
                    or type(token) is not str or type(basis) is not str or (n, token) in linked_hits):
                raise ValueError('동일 타격의 상한 전 피해 관측 및 기록 연결 확인 필요')
            if token == '3:Dynamicmakeoverflowdamage' and basis == 'overflow' and uid == event['target_id']:
                field = 'derived_damage_overflow'
            elif (token == '1:Dynamicmakepostdamage' and basis in ('offered', 'applied')
                  and uid == event.get('summon_instance_id', event['unit_id'])):
                field = 'observed_damage_' + basis
            else:
                raise ValueError('검토된 기록 토큰, 참조 기준 및 실제 기록 유닛 필요')
            key = (n, uid, rid, token)
            if key in indexed:
                raise ValueError('동일 타격 피해 기록 중복')
            linked_hits.add((n, token))
            indexed[key] = _number(event[field], '관측 타격 피해 기록')
            hit_sources[key] = dict(attacker_id=event['unit_id'], target_id=event['target_id'],
                                    trigger_hit=event['trigger_hit'], basis=basis,
                                    **({'summon_instance_id': event['summon_instance_id']} if 'summon_instance_id' in event else {}))
    # Lifecycle values are only available at explicitly observed checkpoints.
    # No stale value is reused at an intervening attack or turn boundary.
    explicit_keys = set(indexed)
    transition_steps = []
    if transitions is not None:
        if type(transitions) is not list or not 1 <= len(transitions) <= 256:
            raise ValueError('피해 기록 변화 1~256개 필요')
        states = {}
        last = -1
        hurt_events = {r['occurrence']: r for r in (replay_trace or [])
                       if r['event'] in ('ally_damage_observed', 'ally_shield_instances_damage')}
        linked_hurts = set()
        absorption_start = {}
        absorption_hits = set()
        action_end_hits = set()
        for row in transitions:
            _shape(row, ('after_occurrence','record_unit_id','record_scope_id','token','operation','before','amount','after')
                   + tuple(k for k in ('hurt_source', 'formula_comparison', 'absorption_comparison', 'action_end_comparison') if isinstance(row, dict) and k in row))
            n,uid,rid = identity(row)
            token = row['token']
            if type(token) is not str or token not in RECORD_TOKENS:
                raise ValueError('미검토 피해 기록 토큰')
            key = (n,uid,rid,token)
            scope = (uid,rid,token)
            if n < last or key in indexed:
                raise ValueError('피해 기록 변화 역순 또는 동일 시점 중복')
            last = n
            operation = row['operation']
            after = _number(row['after'], '관측 이후 기록')
            amount = _number(row['amount'], '관측 변화량')
            if after < 0 or amount < 0:
                raise ValueError('음수 피해 기록 금지')
            hurt_trace = {}
            if 'hurt_source' in row:
                source = row['hurt_source']
                _shape(source, ('basis', 'confirmed_mapping'))
                event = hurt_events.get(n)
                basis = source['basis']
                if (source['confirmed_mapping'] is not True or operation != 'gain' or token != '1:Currenthurtrecord'
                        or roster.get(uid, {}).get('doll_id') != 1063 or event is None or event['unit_id'] != uid
                        or type(basis) is not str or basis not in ('hp_lost', 'hp_and_shield')
                        or n in linked_hurts or n in action_end_hits or n in absorption_hits):
                    raise ValueError('웰로드 동일 피격 사건의 기록 증가 연결 확인 필요')
                expected_gain = Fraction(event['observed_hp_lost'])
                if basis == 'hp_and_shield':
                    expected_gain += Fraction(event['observed_shield_consumed'])
                if Fraction(amount) != expected_gain or expected_gain <= 0:
                    raise ValueError('확인된 피격 기록 증가량 불일치')
                linked_hurts.add(n)
                hurt_trace = dict(hurt_source=dict(basis=basis, occurrence=n, unit_id=uid,
                                                  observed_hp_lost=event['observed_hp_lost'],
                                                  observed_shield_consumed=event['observed_shield_consumed']))
            if operation == 'start':
                if scope in states or row['before'] is not None or amount != after:
                    raise ValueError('피해 기록 초기화 중복 또는 시작값 불일치')
                before = None
            else:
                before = _number(row['before'], '관측 이전 기록')
                if scope not in states or states[scope] != before:
                    raise ValueError('직전 피해 기록 불일치')
                expected = Fraction(before)
                if operation == 'gain' and amount > 0:
                    expected += Fraction(amount)
                elif operation == 'consume' and amount > 0:
                    expected -= Fraction(amount)
                elif operation == 'reset' and amount == before:
                    expected = Fraction(0)
                elif operation == 'observe' and amount == 0:
                    pass
                else:
                    raise ValueError('피해 기록 변화 종류 또는 수량 오류')
                if expected != Fraction(after):
                    raise ValueError('관측 피해 기록 변화량 불일치')
            if 'formula_comparison' in row:
                hurt_trace['formula_comparison'] = _record_delta_comparison(row, revision, roster, uid, n, before, amount)
            if 'absorption_comparison' in row:
                from .bulwark_welrod import compare_absorption
                event = hurt_events.get(n)
                if (operation not in ('gain','observe') or token != '1:Currenthurtrecord'
                        or roster.get(uid,{}).get('doll_id') != 1063 or event is None or event['unit_id'] != uid
                        or n in absorption_hits or n in action_end_hits or n in linked_hurts
                        or any(k in row for k in ('hurt_source', 'formula_comparison'))):
                    raise ValueError('웰로드 동일 피격 및 별도 흡수 기록 관측 필요')
                spec = row['absorption_comparison']
                result = compare_absorption(roster[uid]['rank'], before, amount, spec, event)
                pinned = tuple(Fraction(_number(spec[k], k)) for k in ('start_attack','start_max_hp','initial_max_hp'))
                if uid in absorption_start and absorption_start[uid] != pinned:
                    raise ValueError('웰로드 전투 시작 능력치 관측 불일치')
                absorption_start[uid] = pinned
                absorption_hits.add(n)
                hurt_trace['absorption_comparison'] = result
            if 'action_end_comparison' in row:
                from .bulwark_welrod import compare_action_end_record
                event = hurt_events.get(n)
                if (operation not in ('consume', 'observe') or token != '1:Currenthurtrecord'
                        or roster.get(uid, {}).get('doll_id') != 1063 or event is None or event['unit_id'] != uid
                        or 'observed_enemy_attacker_id' in event or n in action_end_hits or n in absorption_hits
                        or n in linked_hurts or any(k in row for k in ('hurt_source', 'formula_comparison', 'absorption_comparison'))):
                    raise ValueError('웰로드 행동 종료 자체 피해 및 독립 소비 관측 필요')
                hurt_trace['action_end_comparison'] = compare_action_end_record(
                    before, amount, row['action_end_comparison'], event)
                action_end_hits.add(n)
            states[scope] = after
            indexed[key] = after
            transition_steps.append(dict(after_occurrence=n, record_unit_id=uid, record_scope_id=rid, token=token,
                                         operation=operation, before=before, amount=amount, after=after, **hurt_trace))
        # Existing explicit snapshots may not disagree with lifecycle checkpoints;
        # prohibit mixing input sources within a tracked scope even at other times.
        if any(key[1:] in states for key in explicit_keys):
            raise ValueError('동일 기록 범위의 개별 관측과 변화 원장 혼용 금지')
    if type(queries) is not list or not 0<=len(queries)<=64 or (not queries and transitions is None and named_transitions is None):
        raise ValueError('피해 기록 질의 1~64개 필요')
    outputs=[]
    used=set()
    previous=0
    explicit_seen={}
    observed_returns={}
    for q in queries:
        fields=('after_occurrence','formula_unit_id','formula_id','record_unit_id','record_scope_id','other_operands')
        if isinstance(q, dict) and 'observed_raw_return' in q:
            fields += ('observed_raw_return',)
        _shape(q,fields)
        n,uid,rid=identity(q)
        if n<previous:
            raise ValueError('피해 기록 질의 시점 역순')
        previous=n
        owner=_int(q['formula_unit_id'],1,1000000,'수식 소유 인형')
        fid=_int(q['formula_id'],1,10**12,'피해 기록 수식 ID')
        if owner not in roster or fid not in RECORD_FORMULAS or roster[owner]['doll_id']!=RECORD_FORMULAS[fid][0]:
            raise ValueError('피해 기록 수식 소유 인형 불일치')
        _,_,f3,f4,f7,*_=RECORD_FORMULAS[fid]
        _shape(q['other_operands'],f3+f7)
        operands=dict(q['other_operands'])
        trace={}
        for token in f4:
            key=(n,uid,rid,token)
            if key not in indexed:
                raise ValueError('동일 시점 및 범위 피해 기록 관측 누락 (0도 명시 필요)')
            if key in overflow_sources and (owner != overflow_sources[key] or fid not in (10470701, 107320041)):
                raise ValueError('초과 회복 수식 소유자와 회복 제공자 불일치')
            if key in hit_sources:
                source = hit_sources[key]
                allowed_formulas = ((10561001, 10561002) if token == '3:Dynamicmakeoverflowdamage' else
                                    (105809091, 105809092, 106504122, 106505015, 106505025))
                if owner != source['attacker_id'] or fid not in allowed_formulas:
                    raise ValueError('타격 피해 수식 소유자와 실제 공격자 불일치')
            operands[token]=indexed[key]
            used.add(key)
            trace[token]=dict(after_occurrence=n,record_unit_id=uid,record_scope_id=rid,
                              value=indexed[key],kind=('linked_heal_overflow' if key in overflow_sources else
                                    'linked_hit_damage' if key in hit_sources else
                                    'explicit_record_observation' if key in explicit_keys else 'observed_record_transition'))
            if key in overflow_sources:
                trace[token]['healer_id'] = overflow_sources[key]
            if key in hit_sources:
                trace[token].update(hit_sources[key])
        out=calculate_record_formula(revision=revision,doll_id=roster[owner]['doll_id'],rank=roster[owner]['rank'],
                                     formula_id=fid,operands=operands,confirmed=True)
        for token in f3+f7:
            # Same formula/owner/record/frame cannot claim different input values.
            key=(n,owner,uid,rid,fid,token)
            value=out['operands'][token]
            if key in explicit_seen and explicit_seen[key]!=value:
                raise ValueError('동일 수식 시점의 명시 피연산자 불일치')
            explicit_seen[key]=value
        if 'observed_raw_return' in q:
            # Compare raw command returns, never HP loss or estimated final damage.
            # Scale validation permits the 1,000x raw units without rounding.
            value=q['observed_raw_return']
            if type(value) not in (int, str, Decimal):
                raise ValueError('명시적 원시 반환값 필요')
            if len(str(value)) > 160:
                raise ValueError('원시 반환값 길이 초과')
            try:
                observed=Decimal(str(value))
            except ArithmeticError:
                raise ValueError('원시 반환값 숫자 필요') from None
            if (not observed.is_finite() or observed.copy_abs()>Decimal('1e18')
                    or not -100<=observed.as_tuple().exponent<=100):
                raise ValueError('원시 반환값 범위 초과')
            exact=Fraction(observed)
            key=(n,owner,uid,rid,fid)
            if key in observed_returns and observed_returns[key]!=exact:
                raise ValueError('동일 수식 시점의 관측 반환값 불일치')
            observed_returns[key]=exact
            calculated=Fraction(out['exact_raw_fraction'])
            out['raw_return_comparison']=dict(observed_fraction=str(exact),
                                               observed_minus_calculated=str(exact-calculated),
                                               exact_match=exact==calculated,
                                               runtime_binding_confirmed=False, damage_scoring=False)
        outputs.append(dict(out,after_occurrence=n,formula_unit_id=owner,record_trace=trace))
    if not explicit_keys <= used:
        raise ValueError('사용되지 않은 피해 기록 관측')
    named = {}
    if named_transitions is not None:
        from .named_damage_records import compare_named_record_transitions
        named['named_record_ledger'] = compare_named_record_transitions(
            revision=revision, members=members, timeline=timeline, replay_trace=replay_trace, transitions=named_transitions)
    return dict(queries=outputs, **named, **({'transitions': transition_steps} if transitions is not None else {}),
                runtime_binding_confirmed=False,damage_scoring=False,
                scope='Caller-selected record identities at real replay checkpoints; no automatic record update, HP loss mapping or scoring.')
