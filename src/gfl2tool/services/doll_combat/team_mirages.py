"""Bridge reviewed mirage observations into the team timeline without scoring."""
from fractions import Fraction

from .mirage_lifecycle import replay_mirage_lifecycle
from .receipts import _events, _int, _shape
from ..combat_formula_research import _number

EVENT = 'mirage_observed'
ATTACKS = ('resonance', 'collapse', 'summon_basic')


def _ids(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ('target_id', 'recipient_id', 'summon_instance_id', 'unit_id', 'attacker_id') and type(item) is int:
                yield item
            yield from _ids(item)
    elif isinstance(value, list):
        for item in value:
            yield from _ids(item)


class TeamMirages:
    def __init__(self, revision, roster, events):
        self.revision = revision
        self.roster = roster
        self.streams = {}
        self.states = {}
        self.hit_occurrences = []
        self.used_causes = set()
        self.instance_ids = set()
        # Reserve the complete ID namespace, including future targets; never
        # silently interpret a mirage as a normal summon, ally or enemy.
        for e in _events(events):
            if e.get('event') != EVENT:
                continue
            observation = e.get('observation')
            if not isinstance(observation, dict):
                raise ValueError('분신 관측 형식 오류')
            owner = _int(e.get('unit_id'), 1, 1000000, '분신 소유자')
            if owner not in roster or roster[owner]['doll_id'] not in (1077, 1084):
                raise ValueError('검토된 분신 소유자 필요')
            self.streams.setdefault(owner, [])
            if observation.get('event') == 'spawn':
                uid = _int(observation.get('instance_id'), 1, 1000000, '분신 ID')
                if uid in self.instance_ids or uid in roster:
                    raise ValueError('제대 분신 ID 충돌')
                self.instance_ids.add(uid)
        if self.instance_ids and self.instance_ids.intersection(_ids(events)):
            raise ValueError('분신과 제대/적/일반 소환물 ID 충돌')

    def _replay(self, owner):
        member = self.roster[owner]
        state = replay_mirage_lifecycle(revision=self.revision, doll_id=member['doll_id'],
                                        rank=member['rank'], owner_id=owner,
                                        events=self.streams[owner], confirmed=True)
        self.states[owner] = state
        return state

    def turn_start(self, turn, occurrence):
        for owner, stream in self.streams.items():
            stream.append(dict(event='turn_start', occurrence=occurrence, turn=turn))
            self._replay(owner)

    def apply(self, e, turn, enemy, survival, trace=()):
        obs = e['observation']
        kind = obs.get('event')
        owner = e['unit_id']
        n = e['occurrence']
        trigger = obs.get('trigger')
        needs_cause = kind == 'spawn' and trigger in ('marked_death', 'marked_death_summon', 'collapse_hit', 'collapse_hit_summon')
        _shape(e, ('event', 'occurrence', 'unit_id', 'observation') + (('cause_occurrence',) if needs_cause or (kind == 'effect_consume' and 'cause_occurrence' in e) else ()))
        if not turn or kind == 'turn_start' or 'occurrence' in obs:
            raise ValueError('제대 턴 및 분신 관측 번호 필요')
        if owner in survival.allies and survival.allies[owner]['hp'] == 0 and kind != 'remove' and not (kind == 'effect_consume' and 'cause_occurrence' in e):
            raise ValueError('생존 분신 소유자 관측 필요')
        target = obs.get('target_id')
        if target is not None and (type(target) is not int or target in self.roster):
            raise ValueError('외부 분신 대상 필요')
        cause = None
        if needs_cause or kind == 'water_gain':
            reference = _int(e['cause_occurrence'] if needs_cause else obs.get('hit_id'), 1, n-1, '원인 관측')
            cause = next((r for r in enemy.receipts if (r['occurrence'] if needs_cause else r['trigger_hit']) == reference), None)
            if (cause is None or cause['target_id'] != target or
                    enemy.attacks[cause['trigger_hit']]['turn'] != turn):
                raise ValueError('동일 턴·대상의 원인 타격 관측 필요')
            key = (owner, kind, reference)
            if key in self.used_causes:
                raise ValueError('분신 원인 관측 중복 사용')
            if needs_cause:
                if trigger in ('marked_death', 'marked_death_summon') and not cause['observed_killed']:
                    raise ValueError('분신 생성에 적 처치 관측 필요')
                if trigger in ('collapse_hit', 'collapse_hit_summon') and (cause['hit_kind'] != EVENT or cause['unit_id'] != owner or
                        cause['trigger_hit'] not in self.hit_occurrences or enemy.attacks[cause['trigger_hit']].get('summon_instance_id') is not None):
                    raise ValueError('자신의 분신 붕괴 관측 필요')
            else:
                source = cause.get('summon_instance_id', cause['unit_id'])
                if cause['unit_id'] != owner or source != obs.get('source_id') or not (cause['observed_hp_lost'] or cause['observed_shield_consumed']):
                    raise ValueError('탁류 지수의 공격 주체 및 양수 피해 관측 필요')
            self.used_causes.add(key)
        if kind in ATTACKS:
            if target not in enemy.states or enemy.last_attack.get(target, 0) > enemy.last_observation[target]:
                raise ValueError('분신 공격의 최신 적 상태 관측 필요')
            enemy.validate_target(target)
            if kind == 'collapse':
                state = enemy.states[target]
                for field in ('hp', 'max_hp'):
                    if Fraction(_number(obs.get(field), field)) != Fraction(state[field]):
                        raise ValueError('분신 붕괴의 실제 적 체력 관측 불일치')
        if kind in ('spawn_effect', 'effect_consume'):
            recipient = _int(obs.get('recipient_id'), 1, 1000000, '버프 대상')
            if obs.get('buff_id') == 1084084111:
                if recipient not in self.roster or (recipient in survival.allies and survival.allies[recipient]['hp'] == 0
                        and not (kind == 'effect_consume' and 'cause_occurrence' in e)):
                    raise ValueError('생존 아군 미러 서포팅 대상 필요')
            elif obs.get('buff_id') == 1084084131:
                if recipient not in enemy.states:
                    raise ValueError('관측 적 거울상 교란 대상 필요')
                if kind == 'spawn_effect':
                    enemy.validate_target(recipient)
        cause_damage = None
        if kind == 'effect_consume' and 'cause_occurrence' in e:
            reference = _int(e['cause_occurrence'], 1, n-1, '소비 원인 피해')
            # Only a positive, current-turn observed incoming damage event can
            # establish the recipient/source relation. No expiry or inferred hit.
            current = []
            for item in reversed(trace):
                if item['event'] == 'confirmed_turn_start':
                    break
                if item['event'] in ('ally_damage_observed', 'ally_shield_instances_damage'):
                    current.append(item)
            bid = obs['buff_id']
            if bid not in (1084084111, 1084084131):
                raise ValueError('검토된 분신 소비 버프 필요')
            field = 'unit_id' if bid == 1084084111 else 'observed_enemy_attacker_id'
            cause_damage = next((item for item in current if item.get(field) == recipient), None)
            key = (owner, bid, recipient, reference)
            if (not cause_damage or cause_damage['occurrence'] != reference or key in self.used_causes or
                    not (cause_damage.get('observed_hp_lost', 0) or cause_damage.get('observed_shield_consumed', 0))):
                raise ValueError('동일 턴 최신 원인 피해 및 미사용 소비 관측 필요')
            # Cannot consume a buff granted after the referenced damage.
            previous = self.states.get(owner, {}).get('trace', ())
            last_grant = next((item for item in reversed(previous) if item['event'] == 'spawn_effect'
                               and item.get('buff_id') == bid and item.get('recipient_id') == recipient), None)
            if last_grant is None or last_grant['occurrence'] >= reference:
                raise ValueError('피격 전 부여된 분신 버프 필요')
            self.used_causes.add(key)
        if kind == 'fitting_amplify':
            # Resolve cast receipts before the owner-only replay applies the stack.
            cast = obs.get('cast_id')
            hits = [item['occurrence'] for item in self.streams[owner] if item['event'] == 'resonance'
                    and item.get('cast_id') == cast]
            received = {r['trigger_hit'] for r in enemy.receipts if 'derived_damage_overflow' in r}
            if not hits or not set(hits) <= received:
                raise ValueError('공명 시전의 모든 실제 타격 피해 관측 필요')
        self.streams[owner].append(dict(obs, occurrence=n))
        state = self._replay(owner)
        detail = state['trace'][-1]
        result = dict(unit_id=owner, turn=turn, mirage_event=kind, mirage_detail=detail, damage_scoring=False)
        if cause is not None:
            result['cause_receipt_occurrence'] = cause['occurrence']
        if cause_damage is not None:
            result['cause_damage_occurrence'] = cause_damage['occurrence']
        if kind in ATTACKS:
            uid = obs.get('instance_id') if kind in ('resonance', 'summon_basic') else None
            enemy.register_hit(n, turn, target, owner, EVENT, summon_instance_id=uid)
            self.hit_occurrences.append(n)
            result.update(target_id=target, skill_id=obs['skill_id'])
            if uid is not None:
                result['mirage_instance_id'] = uid
        return result

    def result(self, enemy):
        if not self.streams:
            return {}
        observed = {r['trigger_hit'] for r in enemy.receipts if 'derived_damage_overflow' in r}
        if any(n not in observed for n in self.hit_occurrences):
            raise ValueError('분신 공격의 상한 전 피해 및 체력/보호막 감소 관측 필요')
        comparisons = []
        receipts = {r['trigger_hit']:r for r in enemy.receipts}
        for owner, state in self.states.items():
            for row in state['trace']:
                if 'damage_comparison' not in row:
                    continue
                receipt = receipts[row['occurrence']]
                offered = Fraction(receipt['observed_damage_offered'])
                model = row['damage_comparison']['with_title_and_amplification']
                comparisons.append(dict(unit_id=owner, hit_occurrence=row['occurrence'],
                    exact_observed_minus_normal=str(offered-Fraction(model['normal_hit'])),
                    exact_observed_minus_critical=str(offered-Fraction(model['critical_hit'])),
                    observed_damage_offered=receipt['observed_damage_offered'], damage_scoring=False))
        result = dict(team_mirage_states=self.states, unmodeled_mirage_hit_occurrences=self.hit_occurrences)
        if comparisons:
            result['mirage_damage_comparisons'] = comparisons
        return result
