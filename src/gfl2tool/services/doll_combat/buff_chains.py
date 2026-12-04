"""Rank-bound auxiliary buff seeds and observed field30 chains, not trigger inference."""
from .receipts import _bool, _int, _shape
from .skill_graph_catalog import GRADE_AUXILIARY_IDS, GRAPH_NODES

SEED_EVENT = 'auxiliary_buff_observed'
CHAIN_EVENT = 'buff_chain_observed'
EFFECT_EVENT = 'buff_chain_effect_observed'
CHAIN_EVENTS = (SEED_EVENT, CHAIN_EVENT, EFFECT_EVENT)


def chain_references(module, rank, *, include_observed_bridges=True, include_reference_bridges=True, include_observed_removals=True, include_effects=False):
    """Return only reviewed roots and commands reachable at the current rank."""
    rules = getattr(module, 'BUFF_CHAIN_COMMANDS', {})
    bridges = getattr(module, 'BUFF_CHAIN_BRIDGE_COMMANDS', {}) if include_observed_bridges else {}
    extra = getattr(module, 'BUFF_CHAIN_BRIDGED_FIXED_COMMANDS', {}) if include_observed_bridges else {}
    reference_enabled = include_observed_bridges and include_reference_bridges
    reference = getattr(module, 'BUFF_CHAIN_REFERENCE_COMMANDS', {}) if reference_enabled else {}
    reference_numeric = getattr(module, 'BUFF_CHAIN_REFERENCE_NUMERIC_COMMANDS', {}) if reference_enabled else {}
    reference_fixed = getattr(module, 'BUFF_CHAIN_REFERENCE_FIXED_COMMANDS', {}) if reference_enabled else {}
    removals = getattr(module, 'BUFF_CHAIN_OBSERVED_REMOVAL_COMMANDS', {}) if reference_enabled and include_observed_removals else {}
    effects = getattr(module, 'BUFF_CHAIN_EFFECT_COMMANDS', {}) if include_effects and reference_enabled else {}
    transitions = getattr(module, 'BUFF_CHAIN_TRANSITION_COMMANDS', {}) if include_effects and reference_enabled else {}
    stability = getattr(module, 'BUFF_CHAIN_STABILITY_COMMANDS', {}) if include_effects and reference_enabled else {}
    unresolved = getattr(module, 'BUFF_CHAIN_UNRESOLVED_COMMANDS', {}) if include_effects and reference_enabled else {}
    extended = getattr(module, 'BUFF_CHAIN_EXTENDED_REMOVALS', {}) if include_effects and reference_enabled and include_observed_removals else {}
    action_hints = getattr(module, 'BUFF_CHAIN_ACTION_HINTS', {}) if include_effects and reference_enabled else {}
    known = {bid for bid, _ in action_hints} | extended.keys() | stability.keys() | transitions.keys() | effects.keys() | removals.keys() | rules.keys() | bridges.keys() | extra.keys() | reference.keys() | reference_numeric.keys() | reference_fixed.keys()
    roots = []
    for sid in GRADE_AUXILIARY_IDS[module.DOLL_ID, rank]:
        for f, j, kind, bid, _ in GRAPH_NODES.get(('skill', sid), ((),))[0]:
            if f == 8 and kind == 'buff' and bid in known:
                roots.append(dict(auxiliary_skill_id=sid, reference_index=j, buff_id=bid))
    todo = [r['buff_id'] for r in roots]
    commands = {}
    while todo:
        bid = todo.pop()
        if bid in commands or bid not in known:
            continue
        rows = []
        for j, op, selector, target, quantity in (*rules.get(bid, ()), *extra.get(bid, ()), *reference_fixed.get(bid, ())):
            if (30, j, 'buff', target, op) not in GRAPH_NODES['buff', bid][0]:
                raise ValueError('연쇄 버프 원본 참조 불일치')
            rows.append(dict(command_index=j, opcode=op, raw_selector=selector,
                             buff_id=target, literal_quantity=quantity,
                             raw_condition_opcodes=GRAPH_NODES['buff', bid][5]))
            if op == 5:
                todo.append(target)
        for j, selector, target, tail in (*bridges.get(bid, ()), *reference_numeric.get(bid, ()), *reference.get(bid, ())):
            if (30, j, 'buff', target, 5) not in GRAPH_NODES['buff', bid][0]:
                raise ValueError('중간 부여 원본 참조 불일치')
            rows.append(dict(command_index=j, opcode=5, raw_selector=selector,
                             buff_id=target, literal_quantity=None, raw_bridge_tail=tail,
                             quantity_semantics_confirmed=False,
                             **({"raw_quantity_reference": tail[0]} if isinstance(tail[0], str) else {}),
                             raw_condition_opcodes=GRAPH_NODES['buff', bid][5]))
            todo.append(target)
        for j, selector, target, tail in removals.get(bid, ()):
            if (30, j, 'buff', target, 6) not in GRAPH_NODES['buff', bid][0]:
                raise ValueError('관측 제거 원본 참조 불일치')
            rows.append(dict(command_index=j, opcode=6, raw_selector=selector,
                             buff_id=target, literal_quantity=None, raw_removal_tail=tail,
                             quantity_semantics_confirmed=False,
                             raw_condition_opcodes=GRAPH_NODES['buff', bid][5]))
        commands[bid] = sorted(rows, key=lambda row: row['command_index'])
    result = dict(roots=roots, commands=commands, automatic_activation_confirmed=False)
    if include_effects:
        effect_rows = {}
        for bid in commands:
            for j, op, operands in (*effects.get(bid, ()), *transitions.get(bid, ()), *stability.get(bid, ())):
                if GRAPH_NODES['buff', bid][2][j] != op:
                    raise ValueError('연쇄 효과 원본 opcode 불일치')
                effect_rows.setdefault(bid, []).append(dict(command_index=j, opcode=op, raw_operands=operands,
                    raw_condition_opcodes=GRAPH_NODES['buff', bid][5], operand_semantics_confirmed=False))
        result['effects'] = effect_rows
        # Include opaque-only roots in the research view, but never as replayable seeds.
        reachable = set(commands) | {row["buff_id"] for rows in commands.values() for row in rows if row["opcode"] == 5}
        for sid in GRADE_AUXILIARY_IDS[module.DOLL_ID, rank]:
            reachable.update(bid for f, _, kind, bid, _ in GRAPH_NODES.get(('skill', sid), ((),))[0]
                             if f == 8 and kind == 'buff')
        opaque_rows = {}
        for bid in sorted(reachable):
            for j, op, operands in unresolved.get(bid, ()):
                if GRAPH_NODES['buff', bid][2][j] != op:
                    raise ValueError('미해석 연쇄 원본 opcode 불일치')
                hint = action_hints.get((bid,j))
                if hint is not None:
                    if op != 17 or bid not in commands or hint not in ('Buff_MoveAgain','Buff_SecondAp'):
                        raise ValueError('행동 연쇄 원본 분류 불일치')
                    effect_rows.setdefault(bid, []).append(dict(command_index=j, opcode=op, raw_operands=operands,
                        raw_condition_opcodes=GRAPH_NODES['buff',bid][5], operand_semantics_confirmed=False,
                        presentation_hint=hint, action_semantics_confirmed=False))
                    continue
                opaque_rows.setdefault(bid, []).append(dict(command_index=j, opcode=op, raw_operands=operands,
                    raw_condition_opcodes=GRAPH_NODES['buff', bid][5], operand_semantics_confirmed=False,
                    replay_supported=False))
        result['unresolved_effects'] = opaque_rows
        extended_rows = {}
        for bid in sorted(commands):
            for j, op, operands in extended.get(bid, ()):
                if op != 6 or GRAPH_NODES['buff', bid][2][j] != 6:
                    raise ValueError('관측 목록 제거 원본 opcode 불일치')
                target = int(operands[1]) if operands[1] else None
                if target is not None and (30,j,'buff',target,6) not in GRAPH_NODES['buff',bid][0]:
                    raise ValueError('참조형 제거 대상 원본 불일치')
                extended_rows.setdefault(bid, []).append(dict(command_index=j, opcode=op,
                    raw_operands=operands, exact_target_buff_id=target,
                    raw_condition_opcodes=GRAPH_NODES['buff',bid][5], operand_semantics_confirmed=False,
                    target_selection_confirmed=False))
        result['extended_removals'] = extended_rows
    return result


def validate_chain_event(event, *, sequence=False):
    kind = event.get('event')
    common = ('event', 'unit_id', 'recipient_id', 'activation_observed')
    grant = ('observed_stacks', 'remaining_confirmed_ticks')
    if kind == EFFECT_EVENT:
        return validate_chain_effect(event, sequence=sequence)
    if kind == SEED_EVENT:
        fields = ('auxiliary_skill_id', 'reference_index') + grant
    elif kind == CHAIN_EVENT:
        op = _int(event.get('opcode'), 5, 6, '연쇄 명령 opcode')
        fields = ('source_recipient_id', 'source_buff_id', 'command_index', 'opcode') + (grant if op == 5 else ())
    else:
        raise ValueError('검토된 연쇄 이벤트 필요')
    generation = ('source_grant_occurrence',) if sequence and kind == CHAIN_EVENT and 'source_grant_occurrence' in event else ()
    bridge = ('bridge_grant_observed',) if kind == CHAIN_EVENT and 'bridge_grant_observed' in event else ()
    removal = ('observed_remaining_stacks',) if kind == CHAIN_EVENT and 'observed_remaining_stacks' in event else ()
    extended = ('observed_removed_stacks',) if kind == CHAIN_EVENT and 'observed_removed_stacks' in event else ()
    _shape(event, common + fields + generation + bridge + removal + extended + (('occurrence',) if sequence else ()))
    if extended:
        if op != 6 or removal or bridge:
            raise ValueError('제거 목록은 독립 관측으로 입력 필요')
        validate_removed_stacks(event['observed_removed_stacks'])
    if bridge and (op != 5 or event['bridge_grant_observed'] is not True):
        raise ValueError('중간 부여의 명시 관측 필요')
    if removal:
        if op != 6:
            raise ValueError('제거 명령에만 관측 잔여 스택 사용 가능')
        _int(event['observed_remaining_stacks'], 0, 1000000, '관측 잔여 스택')
    if generation:
        _int(event['source_grant_occurrence'], 1, 1000000, '원인 버프 부여 발생 번호')
    if event['activation_observed'] is not True:
        raise ValueError('연쇄 발동 명시 관측 필요')
    for key in ('unit_id', 'recipient_id', 'source_recipient_id'):
        if key in event:
            _int(event[key], 1, 1000000, '수신 또는 제공 인형')
    for key in ('auxiliary_skill_id', 'source_buff_id'):
        if key in event:
            _int(event[key], 1, 10**12, '원본 참조 ID')
    for key in ('reference_index', 'command_index'):
        if key in event:
            _int(event[key], 0, 1024, '참조 번호')
    if 'observed_stacks' in event:
        _int(event['observed_stacks'], 1, 1000000, '관측 활성 스택')
        if event['remaining_confirmed_ticks'] is not None:
            _int(event['remaining_confirmed_ticks'], 1, 1000000, '관측 지속 단위')


def validate_chain_effect(event, *, sequence=False):
    op = _int(event.get('opcode'), 1, 24, '연쇄 효과 opcode')
    if op not in (1, 2, 3, 4, 7, 8, 17, 24) or event.get('activation_observed') is not True:
        raise ValueError('연쇄 효과의 명시 발동 관측 필요')
    common = ('event', 'unit_id', 'source_recipient_id', 'source_buff_id', 'command_index', 'opcode', 'activation_observed')
    if op == 17:
        mode = event.get('action_kind')
        if mode not in ('move_again','extra_action'):
            raise ValueError('재이동 또는 추가 행동 관측 필요')
        action_fields = ('recipient_id','action_kind') + (('observed_tiles',) if mode=='move_again' else ('observed_action_count','allowed_skill_ids'))
    else:
        action_fields = ()
    fields = {17: action_fields, 1: ('recipient_id','hp_before','shield_before','hp_lost','shield_consumed'),
              2: ('recipient_id','current_before','broken_before','current_after','broken_after'),
              3: ('recipient_id','hp_before','hp_recovered'),
              4: ('recipient_id','current_before','broken_before','current_after','broken_after'),
              7: ('recipient_id','points_before','points_after'),
              8: ('recipient_id','skill_id','cooldown_before','cooldown_after'),
              24: ('raw_actor_operand',)}[op]
    generation = ('source_grant_occurrence',) if sequence and 'source_grant_occurrence' in event else ()
    _shape(event, common + fields + generation + (('occurrence',) if sequence else ()))
    for key in ('unit_id', 'source_recipient_id', 'recipient_id'):
        if key in event:
            _int(event[key], 1, 1000000, '제대 또는 원인 수신 ID')
    _int(event['source_buff_id'], 1, 10**12, '원인 버프 ID')
    _int(event['command_index'], 0, 1024, '명령 번호')
    if generation:
        _int(event['source_grant_occurrence'], 1, 1000000, '원인 부여 발생 번호')
    if op == 7:
        for key in ('points_before', 'points_after'):
            _int(event[key], 0, 1000, '관측 지수')
    elif op in (2, 4):
        for key in ('current_before', 'current_after'):
            _int(event[key], 0, 1000000, '관측 안정 지수')
        for key in ('broken_before', 'broken_after'):
            _bool(event[key])
    elif op == 17:
        from .chain_actions import validate_action_observation
        validate_action_observation(event)
    elif op == 24:
        _int(event['raw_actor_operand'], 1, 10**12, '호출 원시 인자')
    elif op == 8:
        _int(event['skill_id'], 1, 2**31-1, '관측 쿨타임 스킬')
        for key in ('cooldown_before','cooldown_after'):
            _int(event[key], 0, 1000, '관측 쿨타임')
    else:
        from .buff_receipts import _nonnegative
        for key in fields[1:]:
            _nonnegative(event[key], key)


def validate_removed_stacks(rows):
    """Explicit one-recipient removal list, independent of raw selector semantics."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError('관측 제거 목록 1~64개 필요')
    seen = set()
    for row in rows:
        _shape(row, ('buff_id', 'stacks_before', 'stacks_after'))
        bid = _int(row['buff_id'], 1, 10**12, '관측 제거 버프 ID')
        before = _int(row['stacks_before'], 1, 1000000, '제거 이전 스택')
        _int(row['stacks_after'], 0, before-1, '제거 이후 스택')
        if bid in seen:
            raise ValueError('관측 제거 목록 버프 중복')
        seen.add(bid)
