"""Observed stability ledger and reviewed Peritya cooldown receipts.

Raw stability arguments are not actual damage. Neither a zero gauge nor a
recovery implies a particular break transition or HP multiplier.
"""
from .mechanics import resolve_doll_mechanics
from .receipts import _bool, _int, _shape
from .sentinel_peritya import SKILL_RECAST_RULES
from .profile import _rank_catalog
from .registry import BY_DOLL
from .skill_graph_catalog import GRAPH_NODES, SKILL_OPCODE2_OPERANDS
from .damage import _selection

STATE_EVENTS = frozenset(('stability_start', 'stability_observed', 'stability_hit',
                          'stability_recovery', 'peritya_cooldown_receipt'))


class TeamStability:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.states = {}
        self.last_observation = {}
        self.receipts = []
        self.cooldowns = []
        self.used_hits = set()
        self.used_cooldown_hits = set()

    def _target(self, value):
        target = _int(value, 1, 1000000, '안정 대상')
        if target not in self.states:
            raise ValueError('안정 지수 초기 관측 필요')
        return target

    def _update(self, target, value, broken, direction):
        state = self.states[target]
        after = _int(value, 0, state['maximum'], '관측 안정 지수')
        broken = _bool(broken)
        before = dict(state)
        if ((direction == 'damage' and after > before['current']) or
                (direction == 'recovery' and after < before['current'])):
            raise ValueError('안정 피해/회복 방향 불일치')
        state.update(current=after, broken=broken)
        return dict(target_id=target, before=before, after=dict(state),
                    observed_delta=after-before['current'])

    def _source(self, value, survival):
        unit = _int(value, 1, 1000000, '제공자')
        if unit not in self.roster or (unit in survival.allies and survival.allies[unit]['hp'] == 0):
            raise ValueError('생존 제대 제공자 필요')
        return unit

    def _nominal(self, unit, sid, command, targets, expected):
        m = self.roster[unit]
        r = resolve_doll_mechanics(revision=self.revision, doll_id=m['doll_id'], rank=m['rank'],
                                   mechanic='direct_receipts', state=dict(skill_id=sid, receipts=[dict(
                                       command_index=command, target_ids=targets, basis_value=None)]))['result']['components'][0]
        if r['kind'] != expected:
            raise ValueError('안정 직접 명령 종류 불일치')
        return r

    def _hit_nominal(self, origin, unit, target, command):
        h = origin['hit']
        selection = h['selection']
        sid = selection['skill_id']
        member = self.roster[unit]
        module = BY_DOLL[member['doll_id']]
        command = _int(command, 0, 1000000, '안정 명령 번호')
        # Formula inputs must be those already bound to the actual hit, not
        # the current stack ledger or a second independently supplied value.
        affine = getattr(module, 'AFFINE_STABILITY_COMMANDS', {})
        if origin['kind'] in ('daiyan_attack', 'confirmed_hit') and sid in affine and 'source_buff_counts' in selection:
            if command != affine[sid]:
                raise ValueError('일차식 안정 명령 번호 불일치')
            result = resolve_doll_mechanics(revision=self.revision, doll_id=member['doll_id'], rank=member['rank'],
                mechanic='affine_receipts', state=dict(skill_id=sid, source_buff_counts=selection['source_buff_counts']))['result']
            matches = [r for r in result['components'] if r['kind']=='base_stability_argument']
            if len(matches)!=1:
                raise ValueError('유일한 검토된 안정 일차식 필요')
            return dict(matches[0], command_index=command, source_skill_id=sid,
                        selected_skill_id=sid, source_hit_kind=origin['kind'],
                        automatic_rule_confirmed=False)
        if origin['kind'] == 'confirmed_hit':
            if 'source_skill_id' in selection:
                # Validate the actual replacement, never inherit the base
                # skill's commands. Only a single reviewed literal attack and
                # exactly one literal opcode2 may be attached to this hit.
                selected = _selection(self.revision, member['doll_id'], selection)
                node = GRAPH_NODES.get(('skill', sid))
                operands = SKILL_OPCODE2_OPERANDS.get(sid, ())
                if (len(selected['components'])!=1 or h['component_index']!=0 or node is None
                        or node[2].count(2)!=1 or len(operands)!=1 or operands[0][0]!=command):
                    raise ValueError('교체 타격의 유일한 실제 안정 명령 필요')
                return dict(command_index=command, raw_value=operands[0][1], kind='base_stability_argument',
                            source_skill_id=sid, selected_skill_id=sid,
                            replaced_skill_id=selection['source_skill_id'],
                            replacement_record_id=selection['replacement_record_id'],
                            source_hit_kind=origin['kind'], automatic_rule_confirmed=False)
            return self._nominal(unit, sid, command, [target], 'base_stability_argument')
        source = getattr(module, 'DEDICATED_STABILITY_SOURCES', {}).get(origin['kind'], {}).get(sid)
        operands = dict(SKILL_OPCODE2_OPERANDS.get(source, ()))
        if command not in operands:
            raise ValueError('고유 타격의 검토된 실제 안정 명령 필요')
        return dict(command_index=command, raw_value=operands[command],
                    kind='base_stability_argument', source_skill_id=source,
                    selected_skill_id=sid, source_hit_kind=origin['kind'],
                    automatic_rule_confirmed=False)

    def apply_chain_stability(self, event, enemy, survival, summons):
        target = self._target(event['recipient_id'])
        op = event['opcode']
        if op == 2:
            if target in self.roster or target in summons or enemy.states.get(target, {}).get('hp') == 0:
                raise ValueError('연쇄 안정 피해는 생존 외부 적 대상 필요')
            last_attack = enemy.last_attack.get(target, 0)
        else:
            if target not in self.roster or survival.allies.get(target, {}).get('hp') == 0:
                raise ValueError('연쇄 안정 회복은 생존 아군 대상 필요')
            last_attack = max(enemy.last_attack.get(target, 0), enemy.last_source_attack.get(target, 0))
        if last_attack > self.last_observation[target]:
            raise ValueError('미처리 이전 타격의 안정 관측 필요')
        before = self.states[target]
        if event['current_before'] != before['current'] or event['broken_before'] is not before['broken']:
            raise ValueError('연쇄 직전 안정 관측 불일치')
        change = self._update(target, event['current_after'], event['broken_after'], 'damage' if op == 2 else 'recovery')
        self.last_observation[target] = event['occurrence']
        return dict(change, occurrence=event['occurrence'], unit_id=event['unit_id'],
                    nominal_change_confirmed=False, direct_hit_confirmed=False)

    def apply_followup(self, attack, row, raw):
        target = self._target(attack['target_id'])
        before = self.states[target]
        if (row['current_before'] != before['current'] or row['broken_before'] is not before['broken']
                or attack['occurrence'] <= self.last_observation[target]):
            raise ValueError('후속 공격 직전 안정 관측 불일치')
        change = self._update(target, row['current_after'], row['broken_after'], 'damage')
        self.last_observation[target] = attack['occurrence']
        record = dict(occurrence=attack['occurrence'], unit_id=attack['unit_id'],
                      skill_id=attack['skill_id'], followup_observed=True,
                      nominal_receipt=dict(command_index=row['command_index'], raw_value=raw),
                      observed_changes=[change])
        self.receipts.append(record)
        return record

    def apply(self, e, turn, hit_ids, survival, followup_attacks=(), *, last_attacks=None):
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        kind, n = e['event'], e['occurrence']
        common = ('event', 'occurrence')
        if kind == 'stability_start':
            _shape(e, common + ('target_id', 'maximum', 'current', 'broken'))
            target = _int(e['target_id'], 1, 1000000, '안정 대상')
            maximum = _int(e['maximum'], 1, 1000000, '관측 최대 안정')
            if target in self.states:
                raise ValueError('중복 안정 초기 관측')
            self.states[target] = dict(maximum=maximum, current=_int(e['current'], 0, maximum, '초기 안정'), broken=_bool(e['broken']))
            self.last_observation[target] = n
            return dict(target_id=target, state=dict(self.states[target]))
        if kind == 'stability_observed':
            _shape(e, common + ('target_id', 'current_after', 'broken_after'))
            target = self._target(e['target_id'])
            if (e['current_after'] == self.states[target]['current'] and
                    e['broken_after'] is self.states[target]['broken'] and
                    (last_attacks or {}).get(target, 0) <= self.last_observation[target]):
                raise ValueError('변화 없는 독립 안정 관측')
            change = self._update(target, e['current_after'], e['broken_after'], None)
            self.last_observation[target] = n
            return change
        if kind == 'stability_hit':
            _shape(e, common + ('trigger_hit', 'command_index', 'current_after', 'broken_after'))
            hit_id = _int(e['trigger_hit'], 1, n-1, '원인 타격')
            origin = hit_ids.get(hit_id)
            if origin is None or origin['turn'] != turn or hit_id in self.used_hits:
                raise ValueError('동일 턴의 미처리 원인 타격 필요')
            h = origin['hit']
            target = self._target(h['target_id'])
            if (hit_id <= self.last_observation[target]
                    or any(i > hit_id and row['hit']['target_id'] == target for i, row in hit_ids.items())
                    or any(r['occurrence'] > hit_id and r['target_id'] == target for r in followup_attacks)):
                raise ValueError('원인 타격 전 관측 및 다음 동일 대상 타격 전 변화 확인 필요')
            unit = h['attacker_id']
            nominal = self._hit_nominal(origin, unit, target, e['command_index'])
            change = self._update(target, e['current_after'], e['broken_after'], 'damage')
            self.used_hits.add(hit_id)
            self.last_observation[target] = n
            record = dict(occurrence=n, unit_id=unit, trigger_hit=hit_id, nominal_receipt=nominal, observed_changes=[change])
            self.receipts.append(record)
            return record
        if kind == 'stability_recovery':
            _shape(e, common + ('unit_id', 'skill_id', 'command_index', 'recipients'))
            unit = self._source(e['unit_id'], survival)
            rows = e['recipients']
            if not isinstance(rows, list) or not 1 <= len(rows) <= len(self.roster):
                raise ValueError('안정 회복 대상 필요')
            targets = []
            for row in rows:
                _shape(row, ('target_id', 'current_after', 'broken_after'))
                target = self._target(row['target_id'])
                if target not in self.roster or target in targets or (target in survival.allies and survival.allies[target]['hp'] == 0):
                    raise ValueError('중복 또는 사망한 아군 안정 회복 대상')
                targets.append(target)
            nominal = self._nominal(unit, e['skill_id'], e['command_index'], targets, 'stability_recovery')
            changes = [self._update(target, row['current_after'], row['broken_after'], 'recovery') for target, row in zip(targets, rows)]
            for target in targets:
                self.last_observation[target] = n
            record = dict(occurrence=n, unit_id=unit, nominal_receipt=nominal, observed_changes=changes)
            self.receipts.append(record)
            return record
        _shape(e, common + ('unit_id', 'skill_id', 'cast_hit_ids', 'cooldown_before', 'cooldown_after'))
        unit = self._source(e['unit_id'], survival)
        m = self.roster[unit]
        sid = e['skill_id']
        grades, _ = _rank_catalog()
        if (m['doll_id'] != 1021 or type(sid) is not int or sid not in SKILL_RECAST_RULES or
                sid not in {r['skill_id'] for r in grades[m['doll_id'], m['rank']]}):
            raise ValueError('페리티아 현재 돌파의 영역 제압 필요')
        ids = e['cast_hit_ids']
        if not isinstance(ids, list) or not 1 <= len(ids) <= 64:
            raise ValueError('같은 시전의 확인된 타격 필요')
        targets = set()
        previous = 0
        for value in ids:
            hit_id = _int(value, previous+1, n-1, '시전 타격 번호')
            previous = hit_id
            origin = hit_ids.get(hit_id)
            if origin is None or origin['turn'] != turn or hit_id in self.used_cooldown_hits:
                raise ValueError('동일 턴의 미처리 시전 타격 필요')
            h = origin['hit']
            if h['attacker_id'] != unit or h['selection']['skill_id'] != sid or h['attack_type'] != 'area':
                raise ValueError('영역 제압 범위 타격 불일치')
            targets.add(h['target_id'])
        before = _int(e['cooldown_before'], 0, 1000000, '감소 전 쿨타임')
        after = _int(e['cooldown_after'], 0, before, '관측 감소 후 쿨타임')
        nominal = SKILL_RECAST_RULES[sid][1] * len(targets)
        self.used_cooldown_hits.update(ids)
        record = dict(occurrence=n, unit_id=unit, skill_id=sid, cast_hit_ids=list(ids), target_ids=sorted(targets),
                      nominal_reduction=nominal, cooldown_before=before, nominal_cooldown_after=max(0, before-nominal),
                      cooldown_after=after, observed_reduction=before-after)
        self.cooldowns.append(record)
        return record

    def result(self):
        return dict(stability_states=self.states, stability_receipts=self.receipts, peritya_cooldown_receipts=self.cooldowns)
