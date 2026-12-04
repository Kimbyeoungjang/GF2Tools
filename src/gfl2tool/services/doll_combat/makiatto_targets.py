"""Opt-in enemy HP/shield/stability continuity; no automatic combat rules."""
from .receipts import _shape, _int
from .makiatto_alva import damage_observation
from ..combat_formula_research import _number

STATE_FIELD = 'target_after'
HIT_EVENTS = ('chain_first_hit', 'chain_second_hit', 'alva_counter_damage', 'ambush_hit_confirmed', 'alva_ultimate', 'alva_direct_attack', 'alva_echo_hit', 'alva_thorn_break_attack')


def target_values(value):
    _shape(value, ('hp', 'shield', 'stability'))
    return {k: _int(v, 0, 10**12, k) for k, v in value.items()}


class TargetLedger:
    def __init__(self):
        self.states = {}
        self.pending = None

    def observe(self, event):
        _shape(event, ('event', 'occurrence', 'target_id', 'before', 'after'))
        target = _int(event['target_id'], 1, 1000000, '적 ID')
        old = self.states.get(target)
        before = None if event['before'] is None else target_values(event['before'])
        after = target_values(event['after'])
        if old != before:
            raise ValueError('적 상태 전후 연속성 불일치')
        if old is not None and old['hp'] == 0 and after['hp'] > 0:
            raise ValueError('동일 적 ID의 부활 관측 미지원')
        self.states[target] = after
        return dict(target_id=target, before=before, after=after, external_observation=True)

    def before_event(self, kind):
        if self.pending is not None and kind != self.pending[0]:
            raise ValueError('추적 대상의 직전 반격/매복 피해 관측 필요')

    def alive(self, target):
        if target in self.states and self.states[target]['hp'] == 0:
            raise ValueError('체력 0인 추적 대상의 공격 또는 행동 미지원')

    def apply(self, event, row, after, supplied, actions, pro_damage=None):
        kind = row['event']
        n = row['occurrence']
        is_pro = kind == 'ice' and event['receipt'].get('event') == 'pro_hit'
        if pro_damage is not None and not is_pro:
            raise ValueError('프로의 수단 타격에만 실제 손실 입력 가능')
        if kind == 'alva_ultimate_multi':
            if supplied:
                raise ValueError('다중 결전기의 대상별 타격 후 상태 필요')
            for source, hit in zip(event['hits'], row['ultimate_multi']['hits']):
                subrow = dict(event='alva_ultimate', occurrence=n, ultimate=hit['ultimate'])
                self.apply({}, subrow, source['target_after'], True, actions)
                hit['target_receipt'] = subrow['target_receipt']
            return
        if kind == 'alva_echo':
            if supplied:
                raise ValueError('서리의 메아리 대상별 상태 필요')
            for source, hit in zip(event['target_afters'], row['echo']['hits']):
                _shape(source, ('target_id','after'))
                if _int(source['target_id'],1,1000000,'적 ID') != hit['attack']['target_id']:
                    raise ValueError('서리의 메아리 대상 순서 불일치')
                subrow = dict(event='alva_echo_hit', occurrence=n, attack=hit['attack'])
                self.apply({},subrow,source['after'],True,actions)
                hit['target_receipt'] = subrow['target_receipt']
            return
        if supplied and kind not in HIT_EVENTS and not is_pro:
            raise ValueError('타격 결과에만 적 상태 입력 가능')
        if kind == 'enemy_action_start':
            self.alive(row['enemy_id'])
        elif kind == 'enemy_action_end' and row['outcome'] == 'executed':
            self.alive(actions[row['action_id']]['enemy_id'])
        elif kind in ('alva_counter', 'makiatto_ambush_observed'):
            hit = row['counter'] if kind == 'alva_counter' else row['ambush']
            target = hit['target_id']
            self.alive(target)
            if target in self.states:
                self.pending = ('alva_counter_damage' if kind == 'alva_counter' else 'ambush_hit_confirmed',
                                n, target, hit.get('nominal_stability_damage'))
        elif kind in HIT_EVENTS or is_pro:
            nominal = None
            if is_pro:
                hit = event['receipt']
                target = _int(hit['target_id'], 1, 1000000, '적 ID')
                if target not in self.states:
                    if supplied or pro_damage is not None:
                        raise ValueError('프로의 수단 초기 적 상태 관측 필요')
                    return
                if pro_damage is None:
                    raise ValueError('추적 대상의 프로의 수단 실제 손실 필요')
                damage = damage_observation(pro_damage)
                if (_number(damage['observed_damage_offered'], '상한 전 피해') != _number(hit['damage_offered'], '프로 피해')
                        or damage['critical_observed'] is not hit['observed_critical']):
                    raise ValueError('프로의 수단 피해/치명 관측 불일치')
                hp, shield = damage['hp_lost'], damage['shield_consumed']
                expected_hp, observed, nominal = None, True, 2
                row['pro_damage_observation'] = damage
            elif kind in ('alva_ultimate','alva_direct_attack','alva_echo_hit','alva_thorn_break_attack'):
                hit = row['ultimate'] if kind == 'alva_ultimate' else row['thorn'] if kind == 'alva_thorn_break_attack' else row['attack']
                target = hit['target_id']
                if target not in self.states:
                    raise ValueError('결전기 초기 적 상태 관측 필요')
                damage = hit['damage_observation']
                hp, shield = damage['hp_lost'], damage['shield_consumed']
                expected_hp, observed = None, True
                nominal = None if kind == 'alva_thorn_break_attack' else hit['models']['displayed_spend']['nominal_stability_damage']
            elif kind.startswith('chain_'):
                hit = row['chain_hit']
                target = hit['target_id']
                hp, shield = hit['observed_hp_lost'], hit['observed_shield_consumed']
                expected_hp = hit['target_hp_after']
                observed = hit['hit_observed']
            else:
                if self.pending is None:
                    if supplied:
                        raise ValueError('초기 적 상태 및 직전 공격 추적 필요')
                    return
                _, ref, target, nominal = self.pending
                if kind == 'alva_counter_damage':
                    if row['counter_occurrence'] != ref or row['target_id'] != target:
                        raise ValueError('반격 피해 원인 불일치')
                    damage = row['damage']
                    observed = True
                else:
                    if row['ambush_occurrence'] != ref:
                        raise ValueError('매복 피해 원인 불일치')
                    observed = row['hit_observed']
                    damage = row.get('damage_observation')
                if observed and damage is None:
                    raise ValueError('명중한 추적 대상의 실제 손실 필요')
                hp, shield = (damage['hp_lost'], damage['shield_consumed']) if damage else (0, 0)
                expected_hp = None
            if target not in self.states:
                if supplied:
                    raise ValueError('초기 적 상태 관측 필요')
                return
            self.alive(target)
            if not supplied:
                raise ValueError('추적 대상의 타격 후 상태 필요')
            old = self.states[target]
            new = target_values(after)
            if old['hp'] - hp != new['hp'] or old['shield'] - shield != new['shield']:
                raise ValueError('적 체력/보호막 손실 연속성 불일치')
            if expected_hp is not None and new['hp'] != expected_hp:
                raise ValueError('한파 잔여 체력 관측 불일치')
            if not observed and old != new:
                raise ValueError('명중 실패의 적 상태 변화는 별도 외부 관측 필요')
            self.states[target] = new
            self.pending = None
            row['target_receipt'] = dict(target_id=target, before=old, after=new, hp_lost=hp,
                shield_consumed=shield, observed_stability_delta=new['stability']-old['stability'],
                nominal_stability_damage=nominal, stability_formula_confirmed=False)
        elif kind in ('ice', 'imprint'):
            receipt = event['receipt']
            if receipt.get('event') == 'attack' and receipt.get('target_id') in self.states:
                raise ValueError('추적 대상의 별도 각인 공격 피해 연동 미지원')

    def finish(self):
        if self.pending is not None:
            raise ValueError('추적 대상의 미완료 공격 피해 관측')
        return dict(targets=self.states, automatic_activation=False, stability_formula_confirmed=False,
                    team_ledger_integrated=False)
