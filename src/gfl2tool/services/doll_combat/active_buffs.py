"""Replay explicitly observed active buffs. No automatic grant, targeting, or game clock."""
from decimal import Decimal
from ..combat_replay_limits import replay_event_limit
from .buff_active_data import ACTIVE_SCALARS
from .chain_scalar_data import CHAIN_SCALARS, PER_STACK_IDS, DISPLAY_REFERENCE_IDS
from .skill_buff_data import ADDITIONAL_SCALARS, CONDITIONAL_SCALARS
from .buff_receipts import _root
from .receipts import _shape, _int, _events
from .skill_graph_catalog import GRAPH_NODES
from .buff_chains import CHAIN_EVENTS, SEED_EVENT, CHAIN_EVENT, EFFECT_EVENT, chain_references, validate_chain_event

from .reference_scalars import REFERENCE_RULES, basis_rows, resolve_reference_scalars

SCALAR_RULES = ACTIVE_SCALARS | CHAIN_SCALARS | ADDITIONAL_SCALARS
STACK_SCALED_IDS = PER_STACK_IDS | ADDITIONAL_SCALARS.keys()

DIRECT_GRANT_EVENT = 'team_cast_buff_observed'
DIRECT_REMOVE_EVENT = 'team_cast_buff_remove_observed'
BOUND_BUFF_EVENTS = (DIRECT_GRANT_EVENT, DIRECT_REMOVE_EVENT)
DIRECT_GRANT_FIELDS = ('command_index', 'recipient_id', 'observed_stacks', 'remaining_confirmed_ticks')


def bound_buff_fields(event):
    fields = DIRECT_GRANT_FIELDS if event['event'] == DIRECT_GRANT_EVENT else ('command_index', 'recipient_id')
    return fields + (('child_activation',) if 'child_activation' in event else ())


def bind_direct_grant(event, resources, turn, seen, manual_seen):
    """Bind a reviewed parent or explicitly activated field3 child to its cast."""
    from .registry import BY_DOLL
    _shape(event, ('event', 'occurrence', 'unit_id', 'cast_occurrence') + bound_buff_fields(event))
    unit = _int(event['unit_id'], 1, 1000000, '시전 인형')
    cast_id = _int(event['cast_occurrence'], 1, event['occurrence']-1, '시전 번호')
    cast = resources.casts.get(cast_id)
    if (not cast or cast['unit_id'] != unit or cast['turn'] != turn
            or resources.latest_cast.get(unit) != cast_id or 'replacement' in cast):
        raise ValueError('동일 턴의 직전 기본 시전 관측 필요')
    sid = cast['skill_id']
    module = BY_DOLL[resources.roster[unit]['doll_id']]
    direct = getattr(module, 'DIRECT_GRANT_CASTS', {}).get(sid, ())
    partial = getattr(module, 'PARTIAL_BUFF_CASTS', {}).get(sid, ())
    refs = tuple((j,bid,5) for j,bid in direct) + partial
    source = sid
    opcode = 5 if event['event'] == DIRECT_GRANT_EVENT else 6
    if 'child_activation' in event:
        child = event['child_activation']
        _shape(child, ('edge_index','source_skill_id','activation_observed'))
        edge = _int(child['edge_index'],0,1024,'후속 참조 번호')
        source = _int(child['source_skill_id'],1,10**12,'후속 스킬')
        if ((not partial and not any(sid in getattr(module,field,{}) for field in ('CHILD_SUMMON_CASTS','DIRECT_SUMMON_CASTS','OPCODE13_CASTS'))) or child['activation_observed'] is not True or source == sid
                or not any(f==3 and j==edge and k=='skill' and target==source
                           for f,j,k,target,op in GRAPH_NODES[('skill',sid)][0])):
            raise ValueError('정확한 1단계 후속 스킬 발동 관측 필요')
        refs = tuple((j,bid,op) for f,j,k,bid,op in GRAPH_NODES.get(('skill',source),((),))[0]
                     if f==17 and k=='buff' and op in (5,6))
    index = _int(event['command_index'], 0, 1024, '직접 버프 명령')
    bid = next((b for j,b,op in refs if j==index and op==opcode), None)
    if bid is None:
        raise ValueError('검토된 버프 부여 또는 특정 제거 명령 필요')
    recipient = _int(event['recipient_id'], 1, 1000000, '수신 대상')
    key = (cast_id, source, index, recipient, opcode)
    if key in seen or key in manual_seen:
        raise ValueError('동일 시전 버프 명령 중복')
    seen.add(key)
    return dict(event='observe_apply' if opcode==5 else 'observe_skill_remove', occurrence=event['occurrence'],
                source_unit_id=unit, skill_id=sid, source_skill_id=source, buff_id=bid,
                **{field:event[field] for field in bound_buff_fields(event) if field!='child_activation'})


def record_manual_cast_buff(event, resources, turn, seen, manual_seen):
    """Prevent duplicate bound/manual receipts in either order; preserve legacy-only replay."""
    if event['event'] not in SKILL_BUFF_EVENTS or 'replacement' in event:
        return
    unit = event.get('source_unit_id')
    if type(unit) is not int:
        return
    cast_id = resources.latest_cast.get(unit)
    cast = resources.casts.get(cast_id)
    if not cast or cast['turn'] != turn or 'replacement' in cast or event.get('skill_id') != cast['skill_id']:
        return
    source = _int(event.get('source_skill_id'),1,10**12,'원본 스킬')
    index = _int(event.get('command_index'),0,1024,'명령 번호')
    recipient = _int(event.get('recipient_id'),1,1000000,'수신 대상')
    opcode = 6 if event['event']=='observe_skill_remove' else 5
    key = (cast_id, source, index, recipient, opcode)
    if key in seen:
        raise ValueError('동일 시전 버프 명령 중복')
    manual_seen.add(key)


SKILL_BUFF_EVENTS = ('observe_active', 'observe_refresh', 'observe_replace', 'observe_skill_remove', 'observe_apply')
VARIANT_FIELDS = ('replacement', 'cast_occurrence')
VARIANT_CHILD_FIELD = 'child_activation'


def variant_child_reference(event):
    """Exact one-hop edge plus explicit activation, not an inferred execution."""
    sid = _int(event['skill_id'], 1, 10**12, '교체 시전 스킬')
    source = _int(event['source_skill_id'], 1, 10**12, '후속 스킬')
    if VARIANT_CHILD_FIELD not in event:
        if source != sid:
            raise ValueError('교체 후속 스킬의 명시 발동 관측 필요')
        return None
    child = event[VARIANT_CHILD_FIELD]
    _shape(child, ('field', 'edge_index', 'activation_observed'))
    field = _int(child['field'], 3, 17, '후속 참조 필드')
    index = _int(child['edge_index'], 0, 1024, '후속 참조 번호')
    if child['activation_observed'] is not True or source == sid:
        raise ValueError('교체 후속 스킬의 명시 발동 관측 필요')
    edges = [e for e in GRAPH_NODES.get(('skill', sid), ((),))[0]
             if e[:4] == (field, index, 'skill', source) and (field == 3 or field == 17 and e[4] == 13)]
    if len(edges) != 1 or ('skill', source) not in GRAPH_NODES:
        raise ValueError('실제 교체 스킬의 정확한 1단계 후속 참조 필요')
    return dict(field=field, edge_index=index, raw_tag=edges[0][4], activation_observed=True)



def variant_buff_reference(revision, member, event, opcode):
    """Actual variant or explicitly observed one-hop child opcode only."""
    from .variant_casts import validate_variant_cast
    replacement = event['replacement']
    _shape(replacement, ('selection', 'confirmed_shared_cooldown_slot'))
    selection = replacement['selection']
    _shape(selection, ('rank', 'skill_id', 'source_skill_id', 'replacement_record_id', 'replacement_confirmed'))
    validate_variant_cast(revision, member['doll_id'], member['rank'], selection['source_skill_id'], replacement)
    sid = _int(event['skill_id'], 1, 10**12, '교체 시전 스킬')
    source = _int(event['source_skill_id'], 1, 10**12, '교체 원본 스킬')
    index = _int(event['command_index'], 0, 1024, '명령 번호')
    bid = _identity_key(event)[1]
    cast = _int(event['cast_occurrence'], 1, event['occurrence']-1, '교체 시전 번호')
    if sid != selection['skill_id']:
        raise ValueError('실제 교체 스킬 불일치')
    child = variant_child_reference(event)
    if (17,index,'buff',bid,opcode) not in GRAPH_NODES.get(('skill',source),((),))[0]:
        raise ValueError('실제 교체 스킬 버프 명령 불일치')
    result = dict(root_skill_id=sid, source_skill_id=source, command_index=index, buff_id=bid, opcode=opcode,
                  replaced_skill_id=selection['source_skill_id'], replacement_record_id=selection['replacement_record_id'],
                  cast_occurrence=cast, automatic_rule_confirmed=False)
    if child is not None:
        result[VARIANT_CHILD_FIELD] = child
    return result


def validate_variant_buff_cast(event, resources, turn):
    """A sequence must witness the exact latest cast, not just a static pair."""
    if event['event'] not in SKILL_BUFF_EVENTS:
        return
    unit = _int(event.get('source_unit_id'), 1, 1000000, '제공자 ID')
    latest = resources.latest_cast.get(unit)
    cast = resources.casts.get(latest)
    if 'replacement' in event or 'cast_occurrence' in event:
        if (not cast or cast['turn'] != turn or 'replacement' not in cast
                or type(event.get('cast_occurrence')) is not int or event['cast_occurrence'] != latest
                or event.get('replacement') != cast['replacement']):
            raise ValueError('동일 턴의 실제 직전 교체 시전 버프 필요')
    elif cast and cast['turn'] == turn and 'replacement' in cast and event.get('skill_id') == cast['skill_id']:
        raise ValueError('교체 시전의 기본 스킬 버프 상속 금지')


BUFF_EVENTS = ('observe_active', 'observe_refresh', 'observe_remove', 'confirmed_duration_tick',
               'observe_stack_delta', 'confirmed_duration_batch', 'observe_replace', 'observe_skill_remove', 'observe_apply')


def removal_reference(module, allowed, sid, source, index, bid):
    """Exact rank-bound opcode-6 reference; full removal is separately observed."""
    if source not in _root(module, allowed, sid) or (17,index,'buff',bid,6) not in GRAPH_NODES.get(('skill',source),((),))[0]:
        raise ValueError('현재 돌파의 직접 또는 후속 버프 제거 명령 불일치')
    return dict(root_skill_id=sid, source_skill_id=source, command_index=index, buff_id=bid, opcode=6)


def _identity_key(event):
    return (_int(event['recipient_id'],1,1000000,'수신 대상'),
            _int(event['buff_id'],1,10**12,'버프 ID'))


def validate_duration_batch(rows):
    """Validate the static shape separately from the branch's active state."""
    if not isinstance(rows,list) or not 1<=len(rows)<=128:
        raise ValueError('지속 단위 감소 대상 1~128개 필요')
    seen=set()
    result=[]
    for item in rows:
        _shape(item,('recipient_id','buff_id','remaining_before','elapsed'))
        key=_identity_key(item)
        prior=_int(item['remaining_before'],1,1000000,'이전 지속 단위')
        elapsed=_int(item['elapsed'],1,prior,'감소 지속 단위')
        if key in seen:
            raise ValueError('지속 대상 중복')
        seen.add(key)
        result.append((key,prior,elapsed))
    return result


def _snapshot(active, model):
    recipients={}
    for (recipient,bid), state in sorted(active.items()):
        row=recipients.setdefault(recipient, {'recipient_id':recipient,'active_buffs':[]})
        rule=SCALAR_RULES.get(bid)
        effects=[]
        if rule and state['stacks']<=rule[1]:
            # One application, even at 8 stacks for explicitly nonstacking Laceration.
            factor = state['stacks'] if bid in STACK_SCALED_IDS else 1
            effects=[dict(property_index=j,channel=ch,value=Decimal(raw)*factor/div) for j,ch,raw,div in rule[-1]]
            if bid in STACK_SCALED_IDS:
                for effect in effects:
                    effect['observed_stack_factor'] = factor
                    if bid in DISPLAY_REFERENCE_IDS:
                        effect['reference_value_evaluated'] = False
        row['active_buffs'].append(dict(buff_id=bid,**state,name=rule[0] if rule else REFERENCE_RULES[bid][0] if bid in REFERENCE_RULES else None,
            raw_group=rule[2] if rule else None,scalar_subset=effects,
            scalar_scope=('display_matched_per_stack_partial' if bid in STACK_SCALED_IDS else 'display_matched_partial') if effects else 'unresolved_or_unsupported_stack_count'))
        if effects and bid in CONDITIONAL_SCALARS:
            category, channel, value, linked = CONDITIONAL_SCALARS[bid]
            row['active_buffs'][-1]['conditional_scalar_subset'] = [dict(
                channel=channel, value=Decimal(value), required_skill_category=category,
                linked_raw_buff_id=linked, automatic_activation_confirmed=False)]
    for row in recipients.values():
        seen_names=set()
        seen_groups=set()
        conflicts=[]
        unresolved=[]
        totals={}
        for item in row['active_buffs']:
            bid=item['buff_id']
            name=item['name']
            group=item['raw_group']
            if not item['scalar_subset']:unresolved.append(bid)
            if (name and name in seen_names) or (group and group in seen_groups):conflicts.append(bid)
            if name:seen_names.add(name)
            if group:seen_groups.add(group)
            for effect in item['scalar_subset']:
                ch=effect['channel']
                totals[ch]=totals.get(ch,Decimal(0))+effect['value']
        row.update(unresolved_buffs=unresolved,possible_conflicts=conflicts,
            additive_scalar_subset=totals if model=='assume_additive' and not unresolved and not conflicts else None)
    return list(recipients.values())


def active_buff_replay(module, allowed, state, rank):
    return _replay(state, lambda event: (module, allowed, {}))


def _team_sources(revision, members):
    from .profile import _identity, _rank_catalog
    if not isinstance(members,list) or not 1<=len(members)<=12:
        raise ValueError('버프 제공 인형 1~12명 필요')
    grades,_=_rank_catalog()
    roster={}
    for member in members:
        _shape(member,('unit_id','doll_id','rank'))
        unit=_int(member['unit_id'],1,1000000,'제공자 ID')
        if unit in roster:raise ValueError('제공자 ID 중복')
        m=_identity(revision,member['doll_id'],member['rank'])
        roster[unit]=(m,{r['skill_id'] for r in grades[member['doll_id'],member['rank']]},{'source_unit_id':unit,'source_doll_id':member['doll_id'],'source_rank':member['rank']})
    def source(event):
        unit=_int(event['source_unit_id'],1,1000000,'제공자 ID')
        if unit not in roster:raise ValueError('제대에 없는 버프 제공자')
        return roster[unit]
    def variant(event, opcode):
        _, _, prov = source(event)
        return variant_buff_reference(revision, dict(doll_id=prov['source_doll_id'], rank=prov['source_rank']), event, opcode)
    return source, variant


def replay_team_buffs(*, revision, members, summation_model, events, reference_bases=None):
    source, variant = _team_sources(revision, members)
    result=_replay(dict(summation_model=summation_model,events=events),source,team=True, variant_lookup=variant)
    if reference_bases is not None:
        # Separate optional nominal projection; never rewrite the historical or
        # current active state used by callbacks, predicates or other engines.
        participants = sorted({uid for uid, _ in basis_rows(reference_bases)})
        snapshot = {r['recipient_id']: r for r in result['recipients']}
        projected = resolve_reference_scalars(snapshot, participants, reference_bases, {})
        rows = [projected[uid] for uid in participants]
        if summation_model == 'separate':
            rows = [dict(row, additive_scalar_subset=None) for row in rows]
        result['reference_projection'] = dict(recipients=rows,
            scope='display_reference_single_observed_stack_nominal_only',
            automatic_activation_confirmed=False, reference_value_evaluated=False,
            after_occurrence=result['history'][-1]['occurrence'] if result['history'] else 0)
    return dict(revision=revision,**result)


class _TeamBuffCheckpoint:
    """Private append-only replay cursor; returned snapshots are read-only to callers.

    Each advance is transactional. The caller owns the cursor for one replay,
    and passes only new, already ordered observations, never a revised prefix.
    """
    def __init__(self, revision, members, summation_model):
        self.revision = revision
        self.model = summation_model
        self.source, self.variant = _team_sources(revision, members)
        self._state = {}

    def advance(self, events):
        result = _replay(dict(summation_model=self.model, events=events), self.source,
                         team=True, variant_lookup=self.variant, checkpoint=self._state)
        return dict(revision=self.revision, **result)


def _replay(state, source_lookup, *, team=False, variant_lookup=None, checkpoint=None):
    _shape(state,('summation_model','events'))
    model=state['summation_model']
    if model not in ('separate','assume_additive'):
        raise ValueError('버프 합산 가정 선택 필요')
    prior_state = checkpoint if checkpoint is not None else {}
    # Mutable stack/duration rows are copied; historical snapshots are never
    # edited by the transition engine. Commit only after the entire suffix succeeds.
    active = {key: row.copy() for key, row in prior_state.get('active', {}).items()}
    history = list(prior_state.get('history', ()))
    variant_seen = set(prior_state.get('variant_seen', ()))
    chain_seen = set(prior_state.get('chain_seen', ()))
    seed_seen = set(prior_state.get('seed_seen', ()))
    generations = dict(prior_state.get('generations', {}))
    ancestry = dict(prior_state.get('ancestry', {}))
    last = history[-1]['occurrence'] if history else 0
    if not isinstance(state['events'], list) or len(history) + len(state['events']) > replay_event_limit():
        raise ValueError(f'이벤트 0~{replay_event_limit()}개 필요')
    for e in _events(state['events']):
        _int(e['occurrence'], last + 1, 1000000, '고유 이벤트 번호')
        last = e['occurrence']
        kind=e.get('event')
        changes=[]
        variant = any(f in e for f in VARIANT_FIELDS)
        variant_fields = VARIANT_FIELDS + ((VARIANT_CHILD_FIELD,) if VARIANT_CHILD_FIELD in e else ()) if variant and team and kind in SKILL_BUFF_EVENTS else ()
        def variant_ref(opcode):
            ref=variant_lookup(e,opcode)
            key=(e['source_unit_id'],ref['cast_occurrence'],ref['source_skill_id'],ref['command_index'],e['recipient_id'])
            if key in variant_seen:
                raise ValueError('동일 교체 시전 버프 명령 중복')
            variant_seen.add(key)
            return ref
        def record(key, before, after, provenance, **extra):
            # Copy scalar-only states so later refreshes cannot mutate history.
            changes.append(dict(recipient_id=key[0],buff_id=key[1],before=before.copy() if before else None,
                                after=after.copy() if after else None,provenance=provenance,**extra))
        effect = None
        if kind == EFFECT_EVENT:
            if not team:
                raise ValueError('제대 버프 연쇄 관측만 지원')
            validate_chain_event(e, sequence=True)
            module, _, provenance = source_lookup(dict(source_unit_id=e['unit_id']))
            origin = (e['source_recipient_id'], e['source_buff_id'])
            prior = active.get(origin)
            if prior is None or prior.get('source_unit_id') != e['unit_id']:
                raise ValueError('동일 제공자의 활성 원인 버프 필요')
            refs = chain_references(module, provenance['source_rank'], include_effects=True)
            ref = next((r for r in refs['effects'].get(origin[1], ()) if r['command_index']==e['command_index'] and r['opcode']==e['opcode']), None)
            if ref is None:
                raise ValueError('현재 돌파의 검토된 연쇄 효과 필요')
            if e.get('source_grant_occurrence', generations[origin]) != generations[origin]:
                raise ValueError('원인 버프 부여 발생 번호 불일치')
            if e['opcode']==17 and ref['presentation_hint'] != {'move_again':'Buff_MoveAgain','extra_action':'Buff_SecondAp'}[e['action_kind']]:
                raise ValueError('관측 행동과 원본 연출 분류 불일치')
            if e['opcode']==24 and e['raw_actor_operand'] != ref['raw_operands'][0]:
                raise ValueError('호출 원시 인자 불일치')
            identity = (origin, generations[origin], e['command_index'], e.get('recipient_id'), e.get('skill_id') if e['opcode']==8 else None)
            if identity in chain_seen:
                raise ValueError('동일 활성 버프 연쇄 명령 중복')
            chain_seen.add(identity)
            effect = dict(ref, field=30, source_buff_id=origin[1], source_recipient_id=origin[0],
                          source_grant_occurrence=generations[origin], unit_id=e['unit_id'],
                          occurrence=e['occurrence'], automatic_activation_confirmed=False)
        elif kind == CHAIN_EVENT and 'observed_removed_stacks' in e:
            if not team:
                raise ValueError('제대 버프 연쇄 관측만 지원')
            validate_chain_event(e, sequence=True)
            module, _, provenance = source_lookup(dict(source_unit_id=e['unit_id']))
            origin = (e['source_recipient_id'], e['source_buff_id'])
            prior = active.get(origin)
            if prior is None or prior.get('source_unit_id') != e['unit_id']:
                raise ValueError('동일 제공자의 활성 원인 버프 필요')
            refs = chain_references(module, provenance['source_rank'], include_effects=True)
            ref = next((r for r in refs['extended_removals'].get(origin[1], ())
                        if r['command_index'] == e['command_index']), None)
            if ref is None:
                raise ValueError('현재 돌파의 검토된 목록 제거 명령 필요')
            generation = generations[origin]
            if e.get('source_grant_occurrence', generation) != generation:
                raise ValueError('원인 버프 부여 발생 번호 불일치')
            identity = (origin, generation, e['command_index'], e['recipient_id'])
            if identity in chain_seen:
                raise ValueError('동일 활성 버프 연쇄 명령 중복')
            rows = e['observed_removed_stacks']
            target = ref['exact_target_buff_id']
            if target is not None and (len(rows) != 1 or rows[0]['buff_id'] != target):
                raise ValueError('참조형 제거 대상 ID 불일치')
            evidence = dict(ref, field=30, source_buff_id=origin[1], source_recipient_id=origin[0],
                            source_grant_occurrence=generation, automatic_activation_confirmed=False)
            # Validate the whole list before any mutation; an origin may itself be removed.
            for row in rows:
                key = (e['recipient_id'], row['buff_id'])
                before = active.get(key)
                if before is None or before['stacks'] != row['stacks_before']:
                    raise ValueError('관측 제거 대상 활성 버프 또는 이전 스택 불일치')
            chain_seen.add(identity)
            for row in rows:
                key = (e['recipient_id'], row['buff_id'])
                before = active[key]
                remaining = row['stacks_after']
                if remaining:
                    active[key] = dict(before, stacks=remaining)
                else:
                    del active[key]
                record(key,before,active.get(key),'declared_buff_chain_list_removal',chain_reference=evidence)
        elif kind in CHAIN_EVENTS:
            if not team:
                raise ValueError('제대 버프 연쇄 관측만 지원')
            validate_chain_event(e, sequence=True)
            module, _, provenance = source_lookup(dict(source_unit_id=e['unit_id']))
            refs = chain_references(module, provenance['source_rank'], include_effects=True)
            recipient = e['recipient_id']
            if kind == SEED_EVENT:
                ref = next((r for r in refs['roots'] if r['auxiliary_skill_id']==e['auxiliary_skill_id']
                            and r['reference_index']==e['reference_index']), None)
                if ref is None:
                    raise ValueError('현재 돌파의 검토된 보조 버프 참조 필요')
                key = (recipient, ref['buff_id'])
                identity = (e['unit_id'], key)
                if identity in seed_seen or key in active:
                    raise ValueError('보조 버프 초기 관측 중복')
                seed_seen.add(identity)
                source = e['auxiliary_skill_id']
                index = e['reference_index']
                parents = ()
                op = 5
                evidence = dict(ref, field=8, automatic_activation_confirmed=False)
            else:
                origin = (e['source_recipient_id'], e['source_buff_id'])
                prior = active.get(origin)
                if prior is None or prior.get('source_unit_id') != e['unit_id']:
                    raise ValueError('동일 제공자의 활성 원인 버프 필요')
                ref = next((r for r in refs['commands'].get(origin[1], ()) if r['command_index']==e['command_index']
                            and r['opcode']==e['opcode']), None)
                if ref is None:
                    raise ValueError('현재 돌파의 검토된 연쇄 명령 필요')
                if ('raw_bridge_tail' in ref) != ('bridge_grant_observed' in e):
                    raise ValueError('중간 부여 명시 관측과 원본 명령 형식 불일치')
                if ('raw_removal_tail' in ref) != ('observed_remaining_stacks' in e):
                    raise ValueError('잔여 스택 명시 관측과 원본 제거 명령 형식 불일치')
                key = (recipient, ref['buff_id'])
                index = e['command_index']
                source = prior['source_skill_id']
                op = e['opcode']
                if e.get('source_grant_occurrence', generations[origin]) != generations[origin]:
                    raise ValueError('원인 버프 부여 발생 번호 불일치')
                identity = (origin, generations[origin], index, recipient)
                if identity in chain_seen:
                    raise ValueError('동일 활성 버프 연쇄 명령 중복')
                chain_seen.add(identity)
                parents = ancestry[origin]
                if op==5 and key in parents:
                    raise ValueError('순환 연쇄 부여는 지원하지 않음')
                evidence = dict(ref, field=30, source_buff_id=origin[1], source_recipient_id=origin[0],
                                source_grant_occurrence=generations[origin], automatic_activation_confirmed=False)
            before = active.get(key)
            if op==5:
                active[key] = dict(stacks=e['observed_stacks'],remaining_confirmed_ticks=e['remaining_confirmed_ticks'],
                                   root_skill_id=source,source_skill_id=source,command_index=index,**provenance,
                                   buff_chain_reference=evidence)
                generations[key] = e['occurrence']
                if key[1] in REFERENCE_RULES:
                    active[key]['reference_grant_occurrence'] = e['occurrence']
                ancestry[key] = (*parents, key)
                record(key,before,active[key],'declared_auxiliary_buff' if kind==SEED_EVENT else 'declared_buff_chain_grant',chain_reference=evidence)
            else:
                if before is None:
                    raise ValueError('연쇄 제거 대상 활성 버프 없음')
                if 'raw_removal_tail' in evidence:
                    remaining = e['observed_remaining_stacks']
                    if remaining >= before['stacks']:
                        raise ValueError('관측 제거 후 스택은 이전보다 작아야 함')
                    if remaining:
                        # A decrease is not a new grant: retain provenance, duration and generation.
                        active[key] = dict(before, stacks=remaining)
                    else:
                        del active[key]
                    record(key,before,active.get(key),'declared_buff_chain_observed_removal',chain_reference=evidence)
                else:
                    del active[key]
                    record(key,before,None,'declared_buff_chain_removal',chain_reference=evidence)
        elif kind in ('observe_active','observe_refresh','observe_replace','observe_apply'):
            _shape(e,('event','occurrence','skill_id','source_skill_id','command_index','recipient_id','buff_id','observed_stacks','remaining_confirmed_ticks')+ (('source_unit_id',) if team else ()) + (('replaced_buff_id',) if kind=='observe_replace' else ()) + variant_fields)
            module,allowed,provenance=source_lookup(e)
            sid=_int(e['skill_id'],1,10**12,'시전 스킬')
            source=_int(e['source_skill_id'],1,10**12,'원본 스킬')
            j=_int(e['command_index'],0,1024,'명령 번호')
            key=_identity_key(e)
            ref = variant_ref(5) if variant else None
            if not variant:
                nodes=_root(module,allowed,sid)
                if source not in nodes or not any(r[0]==j and r[2]==key[1] for r in nodes[source][1]):
                    raise ValueError('현재 돌파의 직접 또는 후속 버프 명령 불일치')
            if kind!='observe_apply' and (key in active)!=(kind=='observe_refresh'):
                raise ValueError('활성 버프 존재 여부와 신규/갱신 불일치')
            stacks=_int(e['observed_stacks'],1,1000000,'확인된 활성 스택')
            ticks=e['remaining_confirmed_ticks']
            if ticks is not None:ticks=_int(ticks,1,1000000,'확인된 남은 지속 단위')
            if kind=='observe_replace':
                old=(key[0],_int(e['replaced_buff_id'],1,10**12,'교체 이전 버프 ID'))
                if old not in active or old==key:
                    raise ValueError('교체 이전 활성 버프 필요')
                old_rule,new_rule=SCALAR_RULES.get(old[1]),SCALAR_RULES.get(key[1])
                if not old_rule or not new_rule or not old_rule[2] or old_rule[2]!=new_rule[2]:
                    raise ValueError('검토된 동일 비영 그룹의 관측 교체만 지원')
                record(old,active.pop(old),None,'declared_replacement')
            before=active.get(key)
            active[key]=dict(stacks=stacks,remaining_confirmed_ticks=ticks,source_skill_id=source,command_index=j,root_skill_id=sid,**provenance)
            generations[key]=e['occurrence']
            if key[1] in REFERENCE_RULES:
                active[key]['reference_grant_occurrence'] = e['occurrence']
            ancestry[key]=(key,)
            if ref is not None: active[key]['variant_reference']=ref
            record(key,before,active[key],'declared_refresh' if before is not None else 'declared_grant', **({'variant_reference':ref} if ref is not None else {}))
        elif kind in ('observe_remove','confirmed_duration_tick','observe_skill_remove','observe_stack_delta'):
            extra_fields = (('skill_id','source_skill_id','command_index') + (('source_unit_id',) if team else ()) if kind=='observe_skill_remove' else ('stacks_before','delta') if kind=='observe_stack_delta' else ())
            _shape(e,('event','occurrence','recipient_id','buff_id')+extra_fields+variant_fields)
            key=_identity_key(e)
            if key not in active:raise ValueError('활성 버프 없음')
            before=active[key].copy()
            extra={}
            if kind=='observe_skill_remove':
                module,allowed,provenance=source_lookup(e)
                ref=variant_ref(6) if variant else removal_reference(module,allowed,_int(e['skill_id'],1,10**12,'시전 스킬'),_int(e['source_skill_id'],1,10**12,'원본 스킬'),_int(e['command_index'],0,1024,'명령 번호'),key[1])
                extra['removal_reference']=dict(ref,**provenance)
                del active[key]
                provenance='declared_linked_removal'
            elif kind=='observe_remove':
                del active[key]
                provenance='declared_removal'
            elif kind=='observe_stack_delta':
                prior=_int(e['stacks_before'],1,1000000,'이전 스택')
                delta=_int(e['delta'],-1000000,1000000,'확인된 스택 증감')
                if prior!=before['stacks'] or not delta or not 0<=prior+delta<=1000000:
                    raise ValueError('스택 이전값 또는 증감 범위 불일치')
                if prior+delta==0:del active[key]
                else:active[key]['stacks']=prior+delta
                provenance='declared_stack_delta'
            else:
                remaining=before['remaining_confirmed_ticks']
                if remaining is None:raise ValueError('지속 단위 미확인 버프')
                if remaining==1:del active[key]
                else:active[key]['remaining_confirmed_ticks']=remaining-1
                provenance='declared_duration_tick'
            record(key,before,active.get(key),provenance,**extra)
        elif kind=='confirmed_duration_batch':
            _shape(e,('event','occurrence','buffs'))
            for key,prior,elapsed in validate_duration_batch(e['buffs']):
                before=active.get(key)
                if before is None or before['remaining_confirmed_ticks']!=prior:
                    raise ValueError('지속 대상 이전 지속 단위 불일치')
                after=dict(before,remaining_confirmed_ticks=prior-elapsed) if prior>elapsed else None
                record(key,before,after,'declared_duration_batch')
            for change in changes:
                key=(change['recipient_id'],change['buff_id'])
                if change['after'] is None:del active[key]
                else:active[key]=change['after'].copy()
        else:raise ValueError('검토되지 않은 버프 이벤트')
        history.append(dict(occurrence=e['occurrence'],event=kind,recipients=_snapshot(active,model),changes=changes, **({'chain_effect_reference':effect} if effect is not None else {})))
    recipients = _snapshot(active, model)
    if checkpoint is not None:
        checkpoint.update(active=active, history=history, variant_seen=variant_seen, chain_seen=chain_seen,
                          seed_seen=seed_seen, generations=generations, ancestry=ancestry)
    return dict(recipients=recipients,history=history,summation_model=model,
        scope='Observed active states only; explicit duration ticks and stack deltas, observed replacements/removals, no automatic turn clock or inferred stack cap, grant, cleanse, priority or callback. Scalar subset excludes unreviewed effects.')
