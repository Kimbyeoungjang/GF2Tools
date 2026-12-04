"""Per-unit resource ledgers on the confirmed team event clock.

The existing rank-bound receipt engine owns arithmetic. Enrollment is optional;
this ledger is not a scheduler and never invents costs, caps or elapsed turns.
"""
from copy import deepcopy

from ..combat_replay_limits import replay_event_limit

from .profile import replay_doll_timeline, reviewed_cast_skills, _rank_catalog
from .registry import BY_DOLL
from .receipts import _int, _shape
from .variant_casts import selection_matches_cast, references_cast_slot, resource_only_variant_reference, validate_variant_cast
from .sentinel_lainie import DOLL_ID as LAINIE
from .sentinel_qiongjiu import DOLL_ID as QIONGJIU
from .sentinel_tololo import DOLL_ID as TOLOLO
from . import roster_springfield as sf

DERIVED_CAST_EVENTS = frozenset(('team_resource_hit_gain', 'team_resource_kill_outcome'))
COMMAND_GAIN_EVENT = 'team_resource_command_gain'
DISPATCH_EVENT = 'team_resource_dispatch_observed'
OPCODE13_EVENT = 'team_resource_opcode13_observed'
RESOURCE_EVENTS = frozenset(('team_resource_start', 'team_resource_event',
                            'team_resource_cast_hits', 'team_resource_peritya_reduction', sf.CYCLE_END)) | DERIVED_CAST_EVENTS | {COMMAND_GAIN_EVENT, DISPATCH_EVENT, OPCODE13_EVENT}
# Dedicated mechanics have their own gauge or nominal support gain ledger.
DEDICATED = frozenset((LAINIE, QIONGJIU, TOLOLO))
ALLOWED = frozenset(('confirmed_skill_cast', 'confirmed_skill_cast_gain',
                     'confirmed_skill_outcome', 'confirmed_skill_reduction',
                     'confirmed_external_gain', 'confirmed_cooldown_elapsed',
                     'confirmed_cooldown_set', 'key_gain', 'key_cooldown'))


def validate_cast_terms(revision, member, entries):
    """Caller-confirmed invariant terms for this unit and exact cast variant only."""
    did, rank = member['doll_id'], member['rank']
    module = BY_DOLL[did]
    allowed = {r['skill_id'] for r in _rank_catalog()[0][did, rank]} & reviewed_cast_skills(module)
    if not isinstance(entries, list) or not 1 <= len(entries) <= 128:
        raise ValueError('확인된 시전 자원 규칙 목록 필요')
    result = []
    for row in entries:
        if not isinstance(row, dict):
            raise ValueError('시전 자원 규칙 형식 오류')
        _shape(row, ('skill_id', 'spent_points', 'cooldown_on_use', 'confirmed_invariant')
               + (('replacement',) if 'replacement' in row else ()))
        sid = _int(row['skill_id'], 1, 1000000000, '시전 자원 규칙 스킬')
        if sid not in allowed or row['confirmed_invariant'] is not True:
            raise ValueError('현재 돌파의 검토된 불변 시전 자원 규칙 필요')
        if 'replacement' in row:
            validate_variant_cast(revision, did, rank, sid, row['replacement'])
        if all(row[k] is None for k in ('spent_points', 'cooldown_on_use')):
            raise ValueError('고정 비용 또는 쿨타임 확인 필요')
        for field in ('spent_points', 'cooldown_on_use'):
            if row[field] is not None:
                _int(row[field], 0, 1000, field)
        if row['spent_points'] is not None and module.SKILL_TERMS.get(sid, (None,))[0] == 'spend_all':
            raise ValueError('전량 소비 스킬 고정 비용 등록 불가')
        if matching_cast_terms(result, row) is not None:
            raise ValueError('동일 시전 자원 규칙 중복')
        result.append(deepcopy(row))
    return result


def matching_cast_terms(entries, cast):
    return next((r for r in entries if r['skill_id'] == cast['skill_id']
                 and r.get('replacement') == cast.get('replacement')), None)


class TeamResources:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.initial = {}
        self.cast_terms = {}
        self.streams = {}
        self.states = {}
        self.springfield_action_ends = set()
        self.springfield_pending = {}
        self.casts = {}
        self.latest_cast = {}
        self.links = {}
        self.gain_links = {}
        self.dispatch_links = {}
        self.opcode13_links = {}
        self.used_hits = set()
        self.observed_followup_gains = []
        self.observed_chain_gauge_changes = []
        self.chain_cooldown_sources = set()
        self.legacy_cooldown_sources = set()

    def _replay(self, unit, stream):
        member = self.roster[unit]
        return replay_doll_timeline(revision=self.revision, doll_id=member['doll_id'],
                                    rank=member['rank'], **self.initial[unit], events=stream)

    def _extend(self, unit, receipt, stream):
        """Resume a validated resource snapshot for history-independent receipts.

        The rank-bound replay remains the only arithmetic/validation engine.
        Linked cast results and key receipts depend on the preceding window or
        occurrence history, so they deliberately use the full replay instead.
        """
        kind = receipt['event']
        if len(stream) > replay_event_limit():
            return None
        if kind == 'confirmed_skill_cast':
            occurrence = receipt.get('occurrence')
            # The standalone profile validates these occurrence IDs together.
            # Never restart that validation from zero for an older cast.
            if type(occurrence) is not int or any(
                    e['event'] in ('confirmed_skill_cast', 'confirmed_skill_gain', 'confirmed_skill_spend')
                    and e['occurrence'] >= occurrence for e in self.streams[unit]):
                return None
        elif kind not in ('confirmed_external_gain', 'confirmed_spend',
                          'confirmed_cooldown_elapsed', 'confirmed_cooldown_set'):
            return None
        before = self.states[unit]
        member = self.roster[unit]
        tail = replay_doll_timeline(revision=self.revision, doll_id=member['doll_id'],
                                    rank=member['rank'], key_ids=self.initial[unit]['key_ids'],
                                    initial_points=before['remaining_points'], point_cap=before['point_cap'],
                                    initial_cooldowns=before['cooldowns'], events=[receipt])
        return dict(tail, events=before['events'] + tail['events'],
                    wasted_gain=before['wasted_gain'] + tail['wasted_gain'])

    def _append(self, unit, receipt, n, turn):
        kind = receipt['event']
        if kind == 'confirmed_skill_cast':
            terms = matching_cast_terms(self.cast_terms.get(unit, ()), receipt) if 'skill_id' in receipt else None
            if terms and any(terms[k] is not None and receipt.get(k) != terms[k] for k in ('spent_points', 'cooldown_on_use')):
                raise ValueError('확인된 불변 시전 자원 규칙과 시전 불일치')
        if kind in ('confirmed_skill_cast_gain', 'confirmed_variant_skill_cast_gain', 'confirmed_skill_outcome', 'confirmed_skill_reduction'):
            cast = self.casts.get(receipt.get('cast_occurrence')) if type(receipt.get('cast_occurrence')) is int else None
            if cast is None or cast['unit_id'] != unit or cast['turn'] != turn or self.latest_cast.get(unit) != receipt['cast_occurrence']:
                raise ValueError('동일 턴의 해당 인형 직전 시전 필요')
        legacy_source = None
        if kind == 'confirmed_skill_outcome' and receipt.get('evidence') is True:
            module = BY_DOLL[self.roster[unit]['doll_id']]
            sid = receipt.get('skill_id')
            ref = getattr(module, 'SKILL_OUTCOME_COMMANDS', {}).get(sid) if type(sid) is int else None
            if ref:
                legacy_source = (turn, unit, ref[0])
                if legacy_source in self.chain_cooldown_sources:
                    raise ValueError('동일 턴 원본 쿨타임 효과의 시전 결과/연쇄 관측 중복')
        stream = self.streams[unit] + [receipt]
        state = self._extend(unit, receipt, stream)
        if state is None:
            state = self._replay(unit, stream)
        if legacy_source is not None:
            self.legacy_cooldown_sources.add(legacy_source)
        self.streams[unit] = stream
        self.states[unit] = state
        if kind == 'confirmed_skill_cast':
            self.casts[n] = dict(unit_id=unit, turn=turn, skill_id=receipt['skill_id'], spent_points=receipt['spent_points'])
            if 'replacement' in receipt:
                self.casts[n]['replacement'] = deepcopy(receipt['replacement'])
            self.latest_cast[unit] = n
        return dict(unit_id=unit, receipt=deepcopy(state['events'][-1]))

    def consume_sleepwalking_points(self, unit, n, turn):
        # Called only by the source-validated nominal sleepwalking event.
        points = self.states[unit]['remaining_points']
        if points:
            self._append(unit, dict(event='confirmed_spend',points=points),n,turn)
        return points

    def validate_hit(self, unit, selection, turn):
        # A linked cast closes its same-skill interval. A later cast must have
        # its own receipt; other unlinked skills remain valid partial replay.
        cast_id = self.latest_cast.get(unit)
        cast = self.casts.get(cast_id)
        if cast is None or cast['turn'] != turn or not isinstance(selection, dict) or not references_cast_slot(selection, cast):
            return
        if not selection_matches_cast(selection, cast):
            raise ValueError('시전과 교체 타격 참조 불일치')
        if cast_id in self.links:
            raise ValueError('연결 완료된 시전에 추가 타격 불가')
        if 'spent_points' in selection and selection['spent_points'] != cast['spent_points']:
            raise ValueError('시전과 타격 소비 지수 불일치')

    def _cast_hits(self, unit, e, turn, hit_ids, enemy):
        kind = e['event']
        peritya = kind == 'team_resource_peritya_reduction'
        derived = kind in DERIVED_CAST_EVENTS
        n = e['occurrence']
        cast_id = _int(e['cast_occurrence'], 1, n-1, '시전 번호')
        cast = self.casts.get(cast_id)
        if cast is None or cast['unit_id'] != unit or cast['turn'] != turn or self.latest_cast.get(unit) != cast_id or cast_id in self.links:
            raise ValueError('동일 턴의 미연결 직전 시전 필요')
        ids = e['cast_hit_ids']
        if not isinstance(ids, list) or not (0 if peritya else 1) <= len(ids) <= 64:
            raise ValueError('시전 타격 목록 오류')
        previous = cast_id
        targets = set()
        for value in ids:
            hit_id = _int(value, previous+1, n-1, '시전 타격 번호')
            previous = hit_id
            origin = hit_ids.get(hit_id)
            if origin is None or origin['turn'] != turn or hit_id in self.used_hits:
                raise ValueError('동일 턴의 미연결 타격 필요')
            h = origin['hit']
            selection = h['selection']
            if (h['attacker_id'] != unit or not selection_matches_cast(selection, cast) or
                    ('spent_points' in selection and selection['spent_points'] != cast['spent_points'])):
                raise ValueError('시전과 타격 스킬/소비 지수 불일치')
            if peritya and (origin['kind'] != 'confirmed_hit' or h['attack_type'] != 'area'):
                raise ValueError('영역 제압 범위 타격 필요')
            if derived and origin['kind'] != 'confirmed_hit':
                raise ValueError('직접 기록된 타격 필요')
            targets.add(h['target_id'])
        # Require every same-skill hit in the confirmed interval, including zero-hit claims.
        matching = {i for i, row in hit_ids.items() if cast_id < i < n and row['turn'] == turn and
                    row['hit']['attacker_id'] == unit and references_cast_slot(row['hit']['selection'], cast)}
        if matching != set(ids):
            raise ValueError('시전 구간에 기록된 동일 스킬 타격 전체 필요')
        record = dict(unit_id=unit, cast_occurrence=cast_id, cast_hit_ids=list(ids), target_ids=sorted(targets))
        if peritya:
            if 'replacement' in cast:
                raise ValueError('교체 시전의 기존 감소 규칙 상속 미지원')
            if self.roster[unit]['doll_id'] != 1021 or cast['skill_id'] not in (10210701, 10210702):
                raise ValueError('페리티아 영역 제압 시전 필요')
            record.update(self._append(unit, dict(event='confirmed_skill_reduction', skill_id=cast['skill_id'],
                                                  cast_occurrence=cast_id, evidence=len(targets)), n, turn))
        if derived:
            if 'replacement' in cast or e['confirmed_complete'] is not True:
                raise ValueError('기본 시전의 완전한 타격 목록 확인 필요')
            module = BY_DOLL[self.roster[unit]['doll_id']]
            sid = cast['skill_id']
            if kind == 'team_resource_hit_gain':
                rule = module.SKILL_GAINS.get(sid)
                if rule is None or rule[0] != 'per_enemy':
                    raise ValueError('검토된 적 명중 수 비례 지수 규칙 필요')
                receipt = dict(event='confirmed_skill_cast_gain', skill_id=sid,
                               cast_occurrence=cast_id, recipient_count=len(targets))
                evidence = dict(distinct_target_count=len(targets))
            else:
                rule = getattr(module, 'SKILL_OUTCOMES', {}).get(sid)
                if rule is None or rule[0] != 'kill' or sid not in module.SKILL_COMPONENTS:
                    raise ValueError('검토된 다중 구성 처치 시전 필요')
                # The component list is caller-confirmed; require one record for
                # every selected component, with identical selection metadata.
                hits = [hit_ids[i]['hit'] for i in ids]
                selection = hits[0]['selection']
                stacks = selection.get('second_target_stacks')
                if (not isinstance(stacks, list) or any(h['selection'] != selection for h in hits)
                        or [h['component_index'] for h in hits] != list(range(1+len(stacks)))):
                    raise ValueError('전체 시전 구성 타격 순서 및 상태 일치 필요')
                observations = {r['trigger_hit']:r for r in enemy.receipts if r['occurrence'] < n}
                if not all(i in observations for i in ids):
                    raise ValueError('모든 시전 타격의 적 체력 감소 관측 필요')
                killed = [observations[i] for i in ids if observations[i]['observed_killed']]
                receipt = dict(event='confirmed_skill_outcome', skill_id=sid,
                               cast_occurrence=cast_id, evidence=bool(killed))
                evidence = dict(kill_observations=[r['occurrence'] for r in killed],
                                observed_killed_target_ids=sorted({r['target_id'] for r in killed}),
                                hit_observations=[observations[i]['occurrence'] for i in ids])
            record.update(self._append(unit, receipt, n, turn),
                          derived_evidence=evidence, provenance='reviewed_rule_from_declared_cast_hits',
                          automatic_game_activation_confirmed=False)
        self.links[cast_id] = record
        self.used_hits.update(ids)
        return deepcopy(record)

    def _gain_grant_matches(self, unit, cast, event):
        module = BY_DOLL[self.roster[unit]['doll_id']]
        marker = getattr(module, 'SKILL_GAIN_RECIPIENT_GRANTS', {}).get(cast['skill_id'])
        return (marker is not None and event['event'] in ('observe_active', 'observe_refresh', 'observe_apply', 'observe_replace')
                and event.get('source_unit_id') == unit and event.get('skill_id') == cast['skill_id']
                and event.get('source_skill_id') == cast['skill_id'] and 'replacement' not in event
                and (event.get('command_index'), event.get('buff_id')) == marker)

    def validate_gain_buff(self, event, turn):
        unit = event.get('source_unit_id')
        if type(unit) is not int:
            return
        cast_id = self.latest_cast.get(unit)
        cast = self.casts.get(cast_id)
        if cast_id in self.gain_links and cast['turn'] == turn and self._gain_grant_matches(unit, cast, event):
            raise ValueError('완전 확인한 지수 수신자 목록 이후 추가 부여 불가')

    def _command_gain(self, unit, e, turn, buffs):
        n = e['occurrence']
        cast_id = _int(e['cast_occurrence'], 1, n-1, '시전 번호')
        cast = self.casts.get(cast_id)
        if (not cast or cast['unit_id'] != unit or cast['turn'] != turn or self.latest_cast.get(unit) != cast_id
                or cast_id in self.gain_links):
            raise ValueError('동일 턴의 미처리 직전 시전 필요')
        sid = cast['skill_id']
        module = BY_DOLL[self.roster[unit]['doll_id']]
        index = _int(e['command_index'], 0, 1024, '지수 명령 번호')
        if 'replacement' in cast:
            ref = resource_only_variant_reference(sid, cast['replacement']['selection'])
            if (ref is None or index != ref['command_index'] or e['activation_observed'] is not True
                    or 'confirmed_recipient_equivalence' in e):
                raise ValueError('교체 시전의 독립 지수 명령 및 발동 관측 필요')
            receipt = dict(event='confirmed_variant_skill_cast_gain',skill_id=sid,cast_occurrence=cast_id,
                           actual_skill_id=ref['actual_skill_id'],command_index=index)
            record = dict(unit_id=unit,cast_occurrence=cast_id,
                          derived_evidence=dict(ref,activation_observed=True,mode='fixed'),
                          provenance='reviewed_variant_gain_from_declared_command',automatic_game_activation_confirmed=False,
                          resource_only=True,complete_skill_damage_confirmed=False)
            record.update(self._append(unit,receipt,n,turn))
            self.gain_links[cast_id]=record
            return deepcopy(record)
        rule = module.SKILL_GAINS.get(sid)
        if (rule is None or rule[0] not in ('fixed', 'per_ally') or e['activation_observed'] is not True
                or getattr(module, 'SKILL_GAIN_COMMANDS', {}).get(sid) != index):
            raise ValueError('검토된 지수 명령 및 발동 관측 필요')
        receipt = dict(event='confirmed_skill_cast_gain', skill_id=sid, cast_occurrence=cast_id)
        evidence = dict(command_index=index, activation_observed=True, mode=rule[0])
        if rule[0] == 'per_ally':
            if e.get('confirmed_recipient_equivalence') is not True:
                raise ValueError('전체 부여 수신자와 지수 획득 대상 일치 확인 필요')
            grants = [b for b in buffs if cast_id < b['occurrence'] < n and self._gain_grant_matches(unit, cast, b)]
            targets = [_int(b['recipient_id'], 1, 1000000, '지수 수신자') for b in grants]
            if any(t not in self.roster for t in targets) or len(targets) != len(set(targets)):
                raise ValueError('중복 없는 제대 아군 수신자 필요')
            receipt['recipient_count'] = len(targets)
            evidence.update(recipient_ids=sorted(targets), grant_occurrences=[b['occurrence'] for b in grants],
                            confirmed_recipient_equivalence=True)
        elif 'confirmed_recipient_equivalence' in e:
            raise ValueError('고정 지수에는 수신자 일치 입력 불필요')
        record = dict(unit_id=unit, cast_occurrence=cast_id, derived_evidence=evidence,
                      provenance='reviewed_gain_from_declared_command', automatic_game_activation_confirmed=False)
        record.update(self._append(unit, receipt, n, turn))
        self.gain_links[cast_id] = record
        return deepcopy(record)

    def _dispatch(self, unit, e, turn):
        from .summon_source_catalog import DISPATCH_OPERANDS
        from .support_springfield import RESOURCE_ONLY_VARIANT_GAINS
        n = e['occurrence']
        cast_id = _int(e['cast_occurrence'], 1, n-1, '호출 원인 시전')
        cast = self.casts.get(cast_id)
        if (not turn or cast is None or cast['unit_id'] != unit or cast['turn'] != turn
                or self.latest_cast.get(unit) != cast_id):
            raise ValueError('동일 턴 직전 시전의 호출 관측 필요')
        module = BY_DOLL[self.roster[unit]['doll_id']]
        if 'replacement' in cast and (module.DOLL_ID != 1047 or cast['skill_id'] not in RESOURCE_ONLY_VARIANT_GAINS):
            raise ValueError('검토된 교체 호출 시전 필요')
        actual = cast['replacement']['selection']['skill_id'] if 'replacement' in cast else cast['skill_id']
        index = _int(e['command_index'], 0, 1024, '호출 명령 번호')
        operand = _int(e['raw_actor_operand'], 1, 10**12, '원본 호출 인자')
        multi = getattr(module, 'MULTI_DISPATCH_CASTS', {}).get(actual)
        if multi is not None:
            if 'source_skill_id' not in e or 'edge_index' not in e or 'replacement' in cast:
                raise ValueError('복수 호출의 원본 스킬 및 참조 번호 필요')
            source = _int(e['source_skill_id'],1,10**12,'호출 원본 스킬')
            edge = None if e['edge_index'] is None else _int(e['edge_index'],0,1024,'후속 참조 번호')
            from .skill_graph_catalog import GRAPH_NODES
            if ((edge,source,index,operand) not in multi or DISPATCH_OPERANDS.get(('skill',source,index))!=operand
                    or (edge is not None and (3,edge,'skill',source,2) not in GRAPH_NODES['skill',actual][0])
                    or e['activation_observed'] is not True or any(r['cast_occurrence']==cast_id and r.get('source_skill_id')==source
                        and r.get('edge_index')==edge and r['command_index']==index for r in self.dispatch_links.values())):
                raise ValueError('검토된 복수 호출의 중복 없는 관측 필요')
            record = dict(unit_id=unit,occurrence=n,cast_occurrence=cast_id,actual_skill_id=actual,source_skill_id=source,
                          edge_index=edge,command_index=index,raw_actor_operand=operand,activation_observed=True,
                          summon_creation_confirmed=False,damage_confirmed=False,provenance='declared_dispatch_observation')
            self.dispatch_links[n] = record
            return deepcopy(record)
        if 'source_skill_id' in e or 'edge_index' in e:
            raise ValueError('단일 호출에 복수 참조 입력 금지')
        if (getattr(module, 'DISPATCH_COMMANDS', {}).get(actual) != (index, operand) or DISPATCH_OPERANDS.get(('skill',actual,index)) != operand
                or e['activation_observed'] is not True or cast_id in self.dispatch_links):
            raise ValueError('검토된 호출 명령의 중복 없는 명시 관측 필요')
        record = dict(unit_id=unit, occurrence=n, cast_occurrence=cast_id, actual_skill_id=actual,
                      command_index=index, raw_actor_operand=operand, activation_observed=True,
                      summon_creation_confirmed=False, damage_confirmed=False,
                      provenance='declared_dispatch_observation')
        self.dispatch_links[cast_id] = record
        return deepcopy(record)

    def _opcode13(self, unit, e, turn):
        from .skill_graph_catalog import GRAPH_NODES
        cast_id = _int(e['cast_occurrence'],1,e['occurrence']-1,'원시 명령 시전')
        cast = self.casts.get(cast_id)
        if (not turn or not cast or cast['unit_id']!=unit or cast['turn']!=turn
                or self.latest_cast.get(unit)!=cast_id or 'replacement' in cast):
            raise ValueError('동일 턴 직전 기본 시전 필요')
        sid = cast['skill_id']
        module = BY_DOLL[self.roster[unit]['doll_id']]
        index = _int(e['command_index'],0,1024,'원시 명령 번호')
        operand = _int(e['raw_operand'],1,10**12,'원시 인자')
        if (getattr(module,'OPCODE13_CASTS',{}).get(sid)!=(index,operand)
                or (17,index,'skill',operand,13) not in GRAPH_NODES['skill',sid][0]
                or cast_id in self.opcode13_links or e['activation_observed'] is not True):
            raise ValueError('검토된 opcode13 명령의 중복 없는 관측 필요')
        row = dict(unit_id=unit, occurrence=e['occurrence'], cast_occurrence=cast_id,
                   skill_id=sid, opcode=13, command_index=index, raw_operand=operand,
                   activation_observed=True, automatic_activation_confirmed=False,
                   operand_semantics_confirmed=False, damage_confirmed=False)
        self.opcode13_links[cast_id] = row
        return deepcopy(row)

    def apply_followup_gain(self, attack, row, raw, turn):
        unit = attack['unit_id']
        if unit not in self.initial:
            raise ValueError('후속 공격의 일반 지수 원장 초기화 필요')
        before = self.states[unit]['remaining_points']
        after = _int(row['points_after'], before, self.states[unit]['point_cap'], '관측 후속 지수')
        if row['points_before'] != before:
            raise ValueError('후속 공격 직전 지수 관측 불일치')
        # Observed delta, not the opcode operand or inferred wasted gain.
        if after > before:
            self._append(unit, dict(event='confirmed_external_gain', points=after-before), attack['occurrence'], turn)
        record = dict(unit_id=unit, occurrence=attack['occurrence'], skill_id=attack['skill_id'],
                      command_index=row['command_index'], raw_operand=raw,
                      points_before=before, points_after=after, observed_gain=after-before,
                      nominal_gain_confirmed=False, wasted_gain_confirmed=False)
        self.observed_followup_gains.append(record)
        return dict(record)

    def apply_chain_gauge(self, event, reference, turn, survival):
        unit = event['recipient_id']
        if unit not in self.initial or survival.allies.get(unit, {}).get('hp') == 0:
            raise ValueError('연쇄 지수 수신자의 생존 및 일반 지수 원장 초기화 필요')
        before = self.states[unit]['remaining_points']
        after = _int(event['points_after'], 0, self.states[unit]['point_cap'], '관측 연쇄 지수')
        if event['points_before'] != before:
            raise ValueError('연쇄 효과 직전 지수 관측 불일치')
        delta = after-before
        if delta:
            self._append(unit, dict(event='confirmed_external_gain' if delta>0 else 'confirmed_spend', points=abs(delta)), event['occurrence'], turn)
        record = dict(reference, recipient_id=unit, points_before=before, points_after=after,
                      observed_delta=delta, nominal_gain_confirmed=False, wasted_gain_confirmed=False)
        self.observed_chain_gauge_changes.append(record)
        return dict(record)

    def apply_chain_cooldown(self, event, reference, turn, survival):
        unit, sid = event['recipient_id'], event['skill_id']
        if unit not in self.initial or survival.allies.get(unit, {}).get('hp') == 0:
            raise ValueError('연쇄 쿨타임 수신자의 생존 및 일반 지수 원장 초기화 필요')
        current = {r['skill_id']: r['remaining'] for r in self.states[unit]['cooldowns']}
        if sid not in current or current[sid] != event['cooldown_before']:
            raise ValueError('등록된 스킬 및 직전 쿨타임 관측 일치 필요')
        origin = (turn, unit, event['source_buff_id']) if unit == event['unit_id'] else None
        if origin in self.legacy_cooldown_sources:
            raise ValueError('동일 턴 원본 쿨타임 효과의 시전 결과/연쇄 관측 중복')
        after = event['cooldown_after']
        # Even a no-change observation closes any pending cast outcome window.
        self._append(unit, dict(event='confirmed_cooldown_set', skill_id=sid, remaining=after), event['occurrence'], turn)
        if origin is not None:
            self.chain_cooldown_sources.add(origin)
        return dict(reference, recipient_id=unit, skill_id=sid, cooldown_before=current[sid],
                    cooldown_after=after, observed_delta=after-current[sid], nominal_change_confirmed=False)

    def apply(self, e, turn, hit_ids, survival, stability, enemy, buffs):
        kind, n = e['event'], e['occurrence']
        unit = _int(e.get('unit_id'), 1, 1000000, '지수 원장 인형')
        if unit not in self.roster or self.roster[unit]['doll_id'] in DEDICATED:
            raise ValueError('일반 지수 원장 대상 아님; 고유 지수 경로 사용 필요')
        if unit in survival.allies and survival.allies[unit]['hp'] == 0:
            raise ValueError('사망 인형 지수 이벤트 미지원')
        common = ('event', 'occurrence', 'unit_id')
        if kind == 'team_resource_start':
            _shape(e, common + ('initial_points', 'point_cap', 'initial_cooldowns', 'key_ids')
                   + (('cast_terms',) if 'cast_terms' in e else ()))
            if unit in self.initial or any(row['hit']['attacker_id'] == unit for row in hit_ids.values()) or any(row['unit_id'] == unit for row in stability.cooldowns):
                raise ValueError('최초 공격 및 기존 쿨타임 관측 전 1회 초기화 필요')
            terms = validate_cast_terms(self.revision, self.roster[unit], e['cast_terms']) if 'cast_terms' in e else []
            self.initial[unit] = {k: deepcopy(e[k]) for k in ('initial_points', 'point_cap', 'initial_cooldowns', 'key_ids')}
            self.streams[unit] = []
            self.states[unit] = self._replay(unit, [])
            if terms:
                self.cast_terms[unit] = terms
            result = dict(unit_id=unit, state=deepcopy(self.states[unit]))
            if terms:
                result['cast_terms'] = deepcopy(terms)
            return result
        if unit not in self.initial:
            raise ValueError('인형별 초기 지수/쿨타임 필요')
        if kind == sf.CYCLE_END:
            _shape(e, common + ('cast_occurrence','hypothesis') + (('extra_action_grant_occurrence',) if 'extra_action_grant_occurrence' in e else ()))
            sf.validate_cycle_flags(e['hypothesis'])
            from .support_springfield import SKILL_GAINS
            cast_id = _int(e['cast_occurrence'],1,1000000,'스프링필드 종료 시전')
            cast = self.casts.get(cast_id)
            state = self.states[unit]
            if (self.roster[unit]['doll_id']!=1047 or self.initial[unit]['key_ids'] or state['point_cap']<4
                    or not turn or not cast or cast['unit_id']!=unit or cast['turn']!=turn
                    or self.latest_cast.get(unit)!=cast_id or cast_id in self.springfield_action_ends
                    or 'replacement' in cast or cast['skill_id'] not in sf.cycle_skills(self.roster[unit]['rank'], e['hypothesis'])):
                raise ValueError('스프링필드 검토된 직전 미종료 시전 필요')
            pending = self.springfield_pending.get(unit)
            linked = e.get('extra_action_grant_occurrence')
            if pending is None:
                if 'extra_action_grant_occurrence' in e:
                    raise ValueError('스프링필드 추가 행동 부여 연결 없음')
            elif type(linked) is not int or pending != (turn,linked) or cast_id<=linked:
                raise ValueError('스프링필드 추가 행동 부여 연결 불일치')
            sid = cast['skill_id']
            before = state['remaining_points']
            if sid != sf.BASIC:
                self._append(unit,dict(event='confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=cast_id),n,turn)
            current = self.states[unit]['remaining_points']
            grant = current == state['point_cap']
            if grant:
                self.consume_sleepwalking_points(unit,n,turn)
            self.springfield_action_ends.add(cast_id)
            self.springfield_pending.pop(unit,None)
            if grant:
                self.springfield_pending[unit]=(turn,n)
            return dict(unit_id=unit,cast_occurrence=cast_id,skill_id=sid,points_before_gain=before,
                nominal_gain=0 if sid == sf.BASIC else SKILL_GAINS[sid][1],applied_gain=current-before,
                points_after_gain=current,consumed=current if grant else 0,
                points_after=self.states[unit]['remaining_points'],extra_action_granted=grant,
                extra_action_buff_id=503000 if grant else None,
                extra_action_grant_occurrence=linked,actual_application_confirmed=False)
        if kind == OPCODE13_EVENT:
            _shape(e, common + ('cast_occurrence', 'command_index', 'raw_operand', 'activation_observed'))
            return self._opcode13(unit,e,turn)
        if kind == DISPATCH_EVENT:
            _shape(e, common + ('cast_occurrence', 'command_index', 'raw_actor_operand', 'activation_observed')
                   + (('source_skill_id','edge_index') if 'source_skill_id' in e or 'edge_index' in e else ()))
            return self._dispatch(unit, e, turn)
        if kind == COMMAND_GAIN_EVENT:
            _shape(e, common + ('cast_occurrence', 'command_index', 'activation_observed')
                   + (('confirmed_recipient_equivalence',) if 'confirmed_recipient_equivalence' in e else ()))
            if not turn:
                raise ValueError('확인된 턴 시작 필요')
            return self._command_gain(unit, e, turn, buffs)
        if kind in ('team_resource_cast_hits', 'team_resource_peritya_reduction') or kind in DERIVED_CAST_EVENTS:
            _shape(e, common + ('cast_occurrence', 'cast_hit_ids') + (('confirmed_complete',) if kind in DERIVED_CAST_EVENTS else ()))
            if not turn:
                raise ValueError('확인된 턴 시작 필요')
            return self._cast_hits(unit, e, turn, hit_ids, enemy)
        _shape(e, common + ('receipt',))
        r = deepcopy(e['receipt'])
        if not isinstance(r, dict) or not isinstance(r.get('event'), str) or r['event'] not in ALLOWED or 'occurrence' in r:
            raise ValueError('지원되는 지수 이벤트 및 공통 발생 번호 필요')
        sub = r['event']
        if not turn and sub != 'key_gain':
            raise ValueError('확인된 턴 시작 필요')
        if sub == 'confirmed_skill_reduction' and self.roster[unit]['doll_id'] == 1021:
            raise ValueError('페리티아 감소는 타격 연결 경로 사용 필요')
        if sub in ('confirmed_skill_cast', 'key_cooldown'):
            r['occurrence'] = n
        if sub == 'key_gain':
            key = r.get('receipt')
            if not isinstance(key, dict) or 'occurrence' in key:
                raise ValueError('키 발동 공통 발생 번호 사용 필요')
            if key.get('event') == 'confirmed_battle_start_gain':
                if turn:
                    raise ValueError('개전 키 획득은 첫 턴 전 필요')
            else:
                if not turn:
                    raise ValueError('반복 키 발동은 확인된 턴 필요')
                key['occurrence'] = n
                if 'turn' in key and key['turn'] != turn:
                    raise ValueError('키 발동 턴 불일치')
                if 'source_unit' in key and (type(key['source_unit']) is not int or key['source_unit'] not in self.roster):
                    raise ValueError('키 발동 원인 제대원 필요')
        return self._append(unit, r, n, turn)

    def result(self):
        return dict(team_resource_states=self.states, team_resource_casts=self.casts,
                    team_resource_cast_terms=self.cast_terms,
                    team_resource_hit_links=self.links, team_resource_gain_links=self.gain_links,
                    team_resource_dispatch_links=self.dispatch_links,
                    team_resource_opcode13_links=self.opcode13_links,
                    team_observed_followup_gains=self.observed_followup_gains,
                    team_observed_chain_gauge_changes=self.observed_chain_gauge_changes,
                    team_resource_wasted_gain_complete={u: not any(r['unit_id']==u for r in self.observed_followup_gains) and not any(r['recipient_id']==u for r in self.observed_chain_gauge_changes)
                                                        for u in self.initial})
