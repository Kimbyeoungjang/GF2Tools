"""Read-only bridge from the validated buff replay to reviewed formulas.

No inferred buffs, automatic effects or damage scoring. Initial/base values are
caller observations pinned once per replay, never reconstructed from panels.
"""
from decimal import Decimal, localcontext

from .active_buffs import replay_team_buffs
from .formula_context import calculate_formula_context, _ROLES_REVIEWED, _BASIS
from .raw_formula_operands import ATTRIBUTE_FORMULAS, COMPOUND_FORMULAS, FORMULAS
from .receipts import _int, _shape
from ..combat_formula_research import _number

_STATIC = {'initial_attack', 'base_defense', 'initial_max_hp', 'initial_raw_critical_damage_permille', 'initial_defense'}
_CURRENT = {'current_attack', 'current_defense', 'current_raw_behit_damage_permille', 'current_special_shield', 'current_hp', 'current_max_hp'}


def _attrs(values, allowed):
    if type(values) is not dict or set(values)-allowed:
        raise ValueError('능력치 관측 종류 불일치')
    result = {k: _number(v, k) for k,v in values.items()}
    if any(v < 0 for k,v in result.items() if k != 'current_raw_behit_damage_permille'):
        raise ValueError('음수 능력치 금지')
    return result


def calculate_formula_ledger(*, revision, members, events, initial_units, queries, confirmed):
    """Replay once and evaluate queries at exact, nondecreasing checkpoints.

    A missing active buff is not evidence of zero unless the ledger has observed
    its removal or the query explicitly supplies an absence observation. Any
    change of provider during a continuous active interval taints provenance
    until full removal; we never assign old stacks to a new provider.
    """
    if confirmed is not True:
        raise ValueError('명시적 원장 관측 확인 필요')
    replay = replay_team_buffs(revision=revision, members=members,
                               summation_model='separate', events=events)
    return _calculate_from_replay(revision=revision,members=members,replay=replay,
                                  initial_units=initial_units,queries=queries,confirmed=confirmed)


def _calculate_from_replay(*, revision, members, replay, initial_units, queries, confirmed, timeline=None, validated_hits=(), shield_transitions=None):
    """Internal only: reuse a validated replay, optionally at full sequence checkpoints."""
    if confirmed is not True:
        raise ValueError('명시적 원장 관측 확인 필요')
    roster = {m['unit_id']: m for m in members}
    if type(initial_units) is not list or not 1 <= len(initial_units) <= 32:
        raise ValueError('초기 관측 유닛 1~32개 필요')
    initial = {}
    for row in initial_units:
        _shape(row, ('unit_id','attributes'))
        uid = _int(row['unit_id'],1,1000000,'초기 유닛')
        if uid in initial:
            raise ValueError('중복 초기 유닛')
        initial[uid] = _attrs(row['attributes'], _STATIC)
    if not set(roster) <= set(initial):
        raise ValueError('제대 초기 유닛 관측 누락')
    # When the ordinary damage replay has already validated reference bases,
    # overlapping static observations must agree. Do not populate missing
    # initial values from future hits or confuse a pre-buff panel with a basis.
    for hit in validated_hits:
        bases = [(r['basis_unit_id'], r['basis_kind'], r['value']) for r in hit.get('reference_bases', ())]
        if 'liushih_initial_attack' in hit['selection']:
            bases.append((hit['attacker_id'], 'initial_attack', hit['selection']['liushih_initial_attack']))
        for uid, kind, value in bases:
            if kind in initial.get(uid,{}) and initial[uid][kind] != _number(value,kind):
                raise ValueError('원장 초기/기초 능력치와 타격 기준값 불일치')
    # Retain only key state needed by the formula bridge, independent of scalar
    # projection and the historical snapshots used by the damage engine.
    checkpoints = {0: ({}, {}, set())}
    active, removed, mixed = {}, {}, set()
    for step in replay['history']:
        n = step['occurrence']
        for change in step['changes']:
            key = (change['recipient_id'], change['buff_id'])
            before, after = change['before'], change['after']
            if after is None:
                active.pop(key, None)
                removed[key] = n
                mixed.discard(key)
            else:
                if before and before.get('source_unit_id') != after.get('source_unit_id'):
                    mixed.add(key)
                active[key] = dict(after, last_change_occurrence=n)
                removed.pop(key, None)
        checkpoints[n] = (dict(active), dict(removed), set(mixed))
    if timeline is not None:
        # Full sequence events without buff changes inherit the most recent
        # validated state, never a later state's buffs.
        prior = checkpoints[0]
        for n in timeline:
            if n in checkpoints:
                prior = checkpoints[n]
            else:
                checkpoints[n] = prior
    if type(queries) is not list or not 1 <= len(queries) <= 64:
        raise ValueError('수식 질의 1~64개 필요')
    outputs, previous = [], 0
    current_seen = {}
    for q in queries:
        _shape(q, ('after_occurrence','formula_unit_id','formula_id','roles','bindings','current_units','observed_absent')
               + tuple(k for k in ('special_shield_from_instances', 'alva_stack_observation') if isinstance(q, dict) and k in q))
        n = _int(q['after_occurrence'],previous,1000000,'수식 원장 시점')
        if n not in checkpoints:
            raise ValueError('실제 원장 발생 번호 또는 시작 시점 0 필요')
        previous = n
        owner = _int(q['formula_unit_id'],1,1000000,'수식 소유 인형')
        fid = _int(q['formula_id'],1,10**12,'수식 ID')
        if owner not in roster or fid not in FORMULAS or FORMULAS[fid][0] != roster[owner]['doll_id']:
            raise ValueError('수식 소유 인형 불일치')
        roles, bindings = q['roles'], q['bindings']
        if type(roles) is not dict or not roles:
            raise ValueError('수식 참조 역할 필요')
        for uid in roles.values():
            _int(uid,1,1000000,'역할 유닛')
            if uid not in initial:
                raise ValueError('초기 역할 유닛 관측 누락')
        # Display-supported owner relationship, not a universal token rule.
        owner_role = {107208011:'actor',103907012:'source',10800811:'source',108008018:'source'}.get(fid)
        if fid in ATTRIBUTE_FORMULAS:
            owner_role = ATTRIBUTE_FORMULAS[fid][5]
        if fid in COMPOUND_FORMULAS:
            owner_role = COMPOUND_FORMULAS[fid][9]
        if owner_role == 'holder':
            owner_role = 'recipient'  # Colphne receives defense from the named holder.
        if owner_role and roles.get(owner_role) != owner:
            raise ValueError('검토된 수식 소유 역할 불일치')
        if fid == 1083080311 and roles.get('source') != owner:
            raise ValueError('시종 공명 제공자 명시 필요')
        _, _, f3, f7, _ = FORMULAS[fid]
        defaults = _ROLES_REVIEWED.get(fid,{})
        if type(bindings) is not dict or set(bindings)-set(f3+f7) or set(f3+f7)-set(bindings)-set(defaults):
            raise ValueError('수식 참조 역할 입력 불일치')
        current = {}
        if type(q['current_units']) is not list or len(q['current_units']) > 32:
            raise ValueError('현재 능력치 관측 목록 오류')
        for row in q['current_units']:
            _shape(row, ('unit_id','after_occurrence','attributes'))
            uid = _int(row['unit_id'],1,1000000,'현재 유닛')
            if uid not in roles.values() or uid in current or type(row['after_occurrence']) is not int or row['after_occurrence'] != n:
                raise ValueError('현재 능력치 중복 또는 관측 시점 불일치')
            current[uid] = _attrs(row['attributes'], _CURRENT)
            for key,value in current[uid].items():
                identity = (n,uid,key)
                if identity in current_seen and current_seen[identity] != value:
                    raise ValueError('동일 시점 현재 능력치 관측 불일치')
                current_seen[identity] = value
        shield_proof = None
        if 'special_shield_from_instances' in q:
            spec = q['special_shield_from_instances']
            _shape(spec, ('confirmed_mapping',))
            role = bindings.get('2:shield_hp_type3,1')
            if (fid not in (10650821, 10650822) or spec['confirmed_mapping'] is not True
                    or shield_transitions is None or type(role) is not str or role not in roles):
                raise ValueError('앨바 특수 보호막 개별 원장 연결 확인 필요')
            recipient = roles[role]
            step = next((r for r in reversed(shield_transitions)
                         if r['unit_id'] == recipient and r['occurrence'] <= n), None)
            if step is None:
                raise ValueError('동일 시점 이전 개별 보호막 초기 관측 필요')
            # The caller explicitly confirms that these three reviewed buff IDs
            # are the special-shield pool. Never substitute the aggregate shield.
            selected = [r for r in step['instances_after'] if r['buff_id'] in (10650801, 10650802, 10650803)]
            if any(r['source_id'] != owner for r in selected):
                raise ValueError('앨바 특수 보호막의 다중 제공자 또는 소유자 불일치')
            with localcontext() as ctx:
                ctx.prec = 256
                value = sum((r['amount'] for r in selected), Decimal(0))
            identity = (n, recipient, 'current_special_shield')
            if identity in current_seen and current_seen[identity] != value:
                raise ValueError('동일 시점 특수 보호막 관측과 원장 불일치')
            current_seen[identity] = value
            current.setdefault(recipient, {})['current_special_shield'] = value
            shield_proof = dict(kind='observed_shield_instances', after_occurrence=n,
                                last_change_occurrence=step['occurrence'], unit_id=recipient,
                                source_unit_id=owner, instances=[dict(r) for r in selected],
                                runtime_binding_confirmed=False)
        absence = set()
        if type(q['observed_absent']) is not list or len(q['observed_absent']) > 256:
            raise ValueError('명시 미보유 관측 목록 오류')
        for row in q['observed_absent']:
            _shape(row, ('unit_id','buff_id'))
            key = (_int(row['unit_id'],1,1000000,'미보유 유닛'),_int(row['buff_id'],1,10**12,'미보유 버프'))
            if key in absence:
                raise ValueError('미보유 관측 중복')
            absence.add(key)
        act, gone, tainted = checkpoints[n]
        counts, evidence = {}, {}
        required = {}
        for token in f7:
            role = bindings.get(token,defaults.get(token))
            if type(role) is not str or role not in roles:
                raise ValueError('참조 역할 명시 필요')
            required[token] = (roles[role],int(token.rsplit(':',1)[1]))
        # Agent's formula has no count operand, but its originating buff must
        # be active and unambiguous for a ledger-backed evaluation.
        anchor = (roles.get('recipient'),fid) if fid == 1083080311 else None
        if anchor is not None and (anchor not in act or act[anchor]['source_unit_id'] != owner or anchor in tainted or act[anchor]['stacks'] != 1):
            raise ValueError('시종 공명 활성 1스택 및 제공자 관측 필요')
        for token,key in required.items():
            if key in act:
                if key in absence or key in tainted:
                    raise ValueError('활성 버프와 미보유 또는 다중 제공자 충돌')
                state = act[key]
                if fid == 103907012 and state.get('source_unit_id') != owner:
                    raise ValueError('방위 지원 제공자 불일치')
                count = state['stacks']
                proof = dict(kind='active_ledger',source_unit_id=state.get('source_unit_id'),
                             last_change_occurrence=state['last_change_occurrence'],
                             reference_grant_occurrence=state.get('reference_grant_occurrence'))
            elif key in gone:
                if key in absence:
                    absence.remove(key)
                count = 0
                proof = dict(kind='observed_removal',last_change_occurrence=gone[key])
            elif key in absence:
                absence.remove(key)
                count = 0
                proof = dict(kind='explicit_absence',after_occurrence=n)
            else:
                raise ValueError('버프 카운트 미관측: 명시 0 또는 제거 기록 필요')
            counts[key] = count
            evidence[token] = proof
        if absence:
            raise ValueError('사용되지 않은 미보유 관측')
        # Frame 0 is a valid ledger checkpoint; RC242 frame IDs start at 1.
        frame = n+1
        snapshot = dict(frame_id=frame,roles=roles,units=[dict(unit_id=uid,frame_id=frame,
                        attributes=initial[uid] | current.get(uid,{}),
                        buff_counts=[dict(buff_id=b,count=c) for (u,b),c in counts.items() if u==uid])
                        for uid in sorted(set(roles.values()))])
        result = calculate_formula_context(revision=revision,doll_id=roster[owner]['doll_id'],rank=roster[owner]['rank'],
                    formula_id=fid,snapshot=snapshot,bindings=bindings,confirmed=True)
        for token in f3:
            basis = _BASIS[fid][token]
            evidence[token] = dict(kind='pinned_initial_basis' if basis in _STATIC else 'current_observation',
                                   after_occurrence=0 if basis in _STATIC else n)
        if shield_proof is not None:
            evidence['2:shield_hp_type3,1'] = shield_proof
        if 'alva_stack_observation' in q:
            from .support_alva import compare_shield_effect_stacks
            if fid not in (10650821, 10650822):
                raise ValueError('앨바 보호막 수식 전용 스택 비교')
            result['shield_stack_comparison'] = compare_shield_effect_stacks(
                roster[owner]['rank'], fid, result['exact_raw_fraction'], shield_proof, q['alva_stack_observation'])
        outputs.append(dict(result,after_occurrence=n,formula_unit_id=owner,operand_provenance=evidence,
                            active_formula_buff=dict(act[anchor]) if anchor is not None else None))
    return dict(revision=revision,queries=outputs,initial_basis_pinned=True,damage_scoring=False,
                scope='Read-only observed buff ledger; no inferred activation, complete game state, mixed-provider allocation or final damage.')
