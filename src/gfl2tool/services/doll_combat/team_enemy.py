"""Explicit enemy HP/shield observations, never expected damage or auto targeting."""
from decimal import localcontext
from fractions import Fraction

from .buff_receipts import _nonnegative
from .receipts import _int, _shape

ENEMY_EVENTS = frozenset(('enemy_state_start', 'enemy_state_observed', 'enemy_hit_observed'))


class TeamEnemy:
    def __init__(self, roster):
        self.roster = roster
        self.states = {}
        self.last_observation = {}
        self.attacks = {}
        self.last_attack = {}
        self.last_source_attack = {}
        self.receipts = []

    def validate_target(self, target):
        if target in self.states and self.states[target]['hp'] == 0:
            raise ValueError('관측된 처치 대상의 후속 타격 미지원')

    def exact_hp_snapshot(self, target):
        """Only fresh, exactly representable pre-hit observations; no rounding."""
        row = self.states.get(target)
        if row is None or self.last_attack.get(target, 0) > self.last_observation[target]:
            return {}
        ratio = Fraction(row['hp']) * 1000 / Fraction(row['max_hp'])
        return {'target_hp_permille': int(ratio)} if ratio.denominator == 1 else {}

    def register_hit(self, occurrence, turn, target, unit, kind, killed=None, *, summon_instance_id=None):
        self.validate_target(target)
        self.attacks[occurrence] = dict(turn=turn, target_id=target, unit_id=unit,
                                       kind=kind, declared_killed=killed,
                                       previous_attack=self.last_attack.get(target,0))
        if summon_instance_id is not None:
            self.attacks[occurrence]['summon_instance_id'] = summon_instance_id
        self.last_attack[target] = occurrence
        self.last_source_attack[unit] = occurrence

    def apply(self, e, turn, summons):
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        kind, n = e['event'], e['occurrence']
        common = ('event', 'occurrence', 'target_id')
        fields = {'enemy_state_start': ('max_hp','hp','shield'),
                  'enemy_state_observed': ('hp_after','shield_after'),
                  'enemy_hit_observed': ('trigger_hit','hp_lost','shield_consumed')}
        _shape(e, common + fields[kind] + (('damage_offered',) if kind == 'enemy_hit_observed' and 'damage_offered' in e else ()))
        target = _int(e['target_id'],1,1000000,'외부 적 대상')
        if target in self.roster or target in summons:
            raise ValueError('적과 아군/소환물 ID 충돌')
        if kind == 'enemy_state_start':
            hp, maximum, shield = (_nonnegative(e[k],k) for k in ('hp','max_hp','shield'))
            if target in self.states or not 0 < hp <= maximum or any(r['target_id']==target for r in self.attacks.values()):
                raise ValueError('최초 타격 전 생존 적 초기 상태 필요')
            self.states[target] = dict(hp=hp,max_hp=maximum,shield=shield)
            self.last_observation[target] = n
            return dict(target_id=target,state=dict(self.states[target]))
        if target not in self.states:
            raise ValueError('적 초기 상태 필요')
        row = self.states[target]
        self.validate_target(target)
        before = dict(row)
        with localcontext() as ctx:
            ctx.prec = 256
            if kind == 'enemy_state_observed':
                hp, shield = (_nonnegative(e[k],k) for k in ('hp_after','shield_after'))
                if hp > row['max_hp'] or ((hp,shield)==(row['hp'],row['shield']) and
                        self.last_attack.get(target,0) <= self.last_observation[target]):
                    raise ValueError('적 독립 상태 관측 오류')
                result = dict(target_id=target,before=before)
            else:
                hit = _int(e['trigger_hit'],1,n-1,'원인 타격')
                origin = self.attacks.get(hit)
                if (origin is None or origin['turn']!=turn or origin['target_id']!=target
                        or hit <= self.last_observation[target]
                        or origin['previous_attack'] > self.last_observation[target]
                        or any(i>hit and r['target_id']==target for i,r in self.attacks.items())):
                    raise ValueError('동일 턴·대상 최신 미처리 실제 타격 필요')
                lost, consumed = (_nonnegative(e[k],k) for k in ('hp_lost','shield_consumed'))
                if lost > row['hp'] or consumed > row['shield']:
                    raise ValueError('적 잔여 체력/보호막 초과 감소')
                extra = {}
                if 'damage_offered' in e:
                    offered = _nonnegative(e['damage_offered'], '상한 적용 전 관측 피해량')
                    if offered < consumed or lost != min(offered-consumed, row['hp']):
                        raise ValueError('관측 피해량과 실제 체력/보호막 감소 불일치')
                    extra = dict(observed_damage_offered=offered, observed_damage_applied=lost+consumed,
                                 derived_damage_overflow=offered-lost-consumed)
                hp, shield = row['hp']-lost, row['shield']-consumed
                killed = hp==0
                if origin['declared_killed'] is not None and origin['declared_killed'] is not killed:
                    raise ValueError('토로로 처치 선언과 적 체력 관측 불일치')
                result = dict(occurrence=n,target_id=target,unit_id=origin['unit_id'],trigger_hit=hit,
                              hit_kind=origin['kind'],before=before,observed_hp_lost=lost,
                              observed_shield_consumed=consumed,observed_killed=killed,
                              provenance='declared_linked_observation',automatic_rule_confirmed=False, **extra)
            if kind == 'enemy_hit_observed' and 'summon_instance_id' in origin:
                result['summon_instance_id'] = origin['summon_instance_id']
            row.update(hp=hp,shield=shield)
            self.last_observation[target] = n
            result['after'] = dict(row)
            if kind == 'enemy_hit_observed':
                self.receipts.append(result)
            return result

    def apply_chain_damage(self, e, turn, summons):
        target, n = e['recipient_id'], e['occurrence']
        if target in self.roster or target in summons or target not in self.states:
            raise ValueError('초기 관측된 외부 적 대상 필요')
        self.validate_target(target)
        row = self.states[target]
        if self.last_attack.get(target,0) > self.last_observation[target]:
            raise ValueError('미처리 이전 타격의 관측 필요')
        before = dict(row)
        hp, shield, lost, consumed = (_nonnegative(e[k], k) for k in ('hp_before','shield_before','hp_lost','shield_consumed'))
        if hp != row['hp'] or shield != row['shield'] or lost > hp or consumed > shield:
            raise ValueError('연쇄 피해 직전 상태 또는 감소량 불일치')
        with localcontext() as ctx:
            ctx.prec = 256
            row.update(hp=hp-lost, shield=shield-consumed)
        # Do not register a direct hit/callback trigger or linked kill. This is a separate observed transition.
        self.last_observation[target] = n
        return dict(occurrence=n, target_id=target, unit_id=e['unit_id'], before=before, after=dict(row),
                    observed_hp_lost=lost, observed_shield_consumed=consumed, observed_killed=row['hp']==0,
                    modeled_damage_confirmed=False, direct_hit_confirmed=False)

    def linked_kill(self, occurrence, unit, turn):
        for row in self.receipts:
            if (row['occurrence'] == occurrence and row['unit_id'] == unit
                    and row['observed_killed'] and self.attacks[row['trigger_hit']]['turn'] == turn
                    and row['hit_kind'] != 'summon_attack_observed' and 'summon_instance_id' not in row):
                return row
        raise ValueError('동일 턴 자신의 직접/후속 타격 처치 관측 필요')

    def result(self):
        return dict(enemy_survival_states=self.states,enemy_hit_receipts=self.receipts,
                    enemy_state_freshness={target: dict(last_observation=self.last_observation[target],
                                                       last_attack=self.last_attack.get(target),
                                                       fresh=self.last_observation[target] >= self.last_attack.get(target,0))
                                           for target in self.states},
                    enemy_survival_scope='Declared enemy HP and aggregate shields only; no inferred overkill, absorption, revival, death triggers or damage counter equivalence.')
