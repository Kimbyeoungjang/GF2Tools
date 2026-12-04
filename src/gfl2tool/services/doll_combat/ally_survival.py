"""Opt-in allied HP and total shield continuity, coupled to stability hits."""
from fractions import Fraction
from .receipts import _shape, _int, _bool
from ..combat_formula_research import _number


class AllySurvival:
    def __init__(self, bridge, vitals):
        self.bridge, self.vitals = bridge, vitals
        self.states, self.frost_checkpoints = {}, {}
        self.hit_count = 0

    @staticmethod
    def amount(value):
        value = Fraction(_number(value, '아군 생존 관측값'))
        if value < 0:
            raise ValueError('음수 생존 관측 불가')
        return value

    def snapshot(self, raw):
        _shape(raw, ('hp', 'max_hp', 'shield'))
        hp, cap, shield = (self.amount(raw[k]) for k in ('hp', 'max_hp', 'shield'))
        if not 0 < cap or hp > cap:
            raise ValueError('체력 상한 및 잔량 확인 필요')
        return dict(hp=hp, max_hp=cap, shield=shield)

    def frost(self, recipient):
        return self.bridge.shield if recipient == self.bridge.owner else self.bridge.own_shield

    def frost_checkpoint(self, recipient):
        frost = self.frost(recipient)
        return None if frost is None else (frost['instance_id'], self.amount(frost['amount']))

    def own_vitals(self, recipient):
        return self.vitals if recipient == self.bridge.owner else None

    def apply(self, event, stability):
        recipient = stability['recipient_id']
        old = self.states.get(recipient)
        if 'survival' not in event:
            if old is not None:
                raise ValueError('생존 추적 아군의 연속 생존 관측 필요')
            return None
        raw = event['survival']
        hit = event['event'] == 'ally_stability_damage'
        vitals = self.own_vitals(recipient)
        fields = ('before', 'after', 'isolated_observed')
        if vitals is not None:
            fields += ('vitals_total_confirmed',)
        if hit:
            fields += ('hp_lost', 'shield_lost', 'frost_after')
            if vitals is not None:
                fields += ('vitals_effect_after',)
        _shape(raw, fields)
        if not _bool(raw['isolated_observed']):
            raise ValueError('분리된 생존 관측 필요')
        before = None if raw['before'] is None else self.snapshot(raw['before'])
        after = self.snapshot(raw['after'])
        if old != before or (before is not None and before['max_hp'] != after['max_hp']):
            raise ValueError('아군 생존 전후 연속성 필요')
        if before is not None and before['hp'] == 0 and after['hp'] != 0:
            raise ValueError('부활 관측 미지원')
        frost = self.frost(recipient)
        frost_before = None if frost is None else self.amount(frost['amount'])
        if vitals is not None:
            # Opt-in survival contract explicitly defines Vitals.shield as total shield.
            if not _bool(raw['vitals_total_confirmed']):
                raise ValueError('기존 보호막 값의 전체 보호막 의미 확인 필요')
            expected = before if hit else after
            if expected is None or Fraction(vitals.shield) != expected['shield']:
                raise ValueError('마키아토 전체 보호막 원장과 불일치')
        result = dict(recipient_id=recipient, before=before, after=after, automatic_activation=False)
        if hit:
            if self.frost_checkpoints.get(recipient) != self.frost_checkpoint(recipient):
                raise ValueError('혹한 보호막 외부 변화 이후 전체 보호막 동기화 필요')
            if before is None or before['hp'] == 0:
                raise ValueError('생존 초기 상태 및 생존 대상 필요')
            hp_lost, shield_lost = (self.amount(raw[k]) for k in ('hp_lost', 'shield_lost'))
            if before['hp'] - after['hp'] != hp_lost or before['shield'] - after['shield'] != shield_lost:
                raise ValueError('체력/전체 보호막 손실 불일치')
            frost_after = None if raw['frost_after'] is None else self.amount(raw['frost_after'])
            if (frost_before is None) != (frost_after is None):
                raise ValueError('추적된 혹한 보호막의 이후 관측 필요')
            if frost_before is not None:
                if (frost_before > before['shield'] or frost_after > after['shield']
                        or not 0 <= frost_before-frost_after <= shield_lost):
                    raise ValueError('혹한 보호막과 전체 손실 불일치')
                self.bridge.update_shield(frost['amount'], str(_number(raw['frost_after'], '혹한 보호막')),
                                          frost['instance_id'] if frost_after else None,
                                          own=recipient != self.bridge.owner)
            if vitals is not None:
                vitals.shield_change(dict(shield_before=raw['before']['shield'], shield_after=raw['after']['shield'],
                                          effect_before=vitals.effect, effect_after=_bool(raw['vitals_effect_after'])))
                vitals.used_enemy_actions.add(stability['enemy_action_id'])
            result.update(hp_lost=hp_lost, shield_lost=shield_lost, applied_damage=hp_lost+shield_lost,
                          frost_before=frost_before, frost_after=frost_after,
                          enemy_action_id=stability['enemy_action_id'], hit_index=stability.get('hit_index'),
                          stability_before=stability['before'], stability_after=stability['after'])
            self.hit_count += 1
        elif frost_before is not None and frost_before > after['shield']:
            raise ValueError('혹한 보호막이 전체 보호막보다 클 수 없음')
        self.states[recipient] = after
        self.frost_checkpoints[recipient] = self.frost_checkpoint(recipient)
        return result

    def sync(self, event):
        _shape(event, ('event', 'occurrence', 'recipient_id', 'survival'))
        recipient = _int(event['recipient_id'], 1, 1000000, '생존 동기화 대상')
        old = self.states.get(recipient)
        if old is None or not isinstance(event['survival'], dict):
            raise ValueError('기존 생존 원장 필요')
        after = self.snapshot(event['survival'].get('after'))
        if old['hp'] != after['hp']:
            raise ValueError('별도 보호막 동기화에서 체력 변화 불가')
        return self.apply(event, dict(recipient_id=recipient))

    def check_attack(self, kind, event):
        if kind in ('alva_counter', 'alva_direct_attack', 'alva_echo', 'alva_ultimate', 'alva_ultimate_multi'):
            payload = event.get('cast') if kind == 'alva_ultimate_multi' else event.get('receipt')
            if isinstance(payload, dict):
                recipient = payload.get('unit_id' if kind == 'alva_counter' else 'provider_id')
                if type(recipient) is int and recipient in self.states:
                    hp = self.states[recipient]['hp']
                    if not hp or hp != self.amount(event.get('provider_hp')):
                        raise ValueError('앨바 공격 체력과 생존 원장 불일치')
        elif (kind in ('makiatto_ambush_observed', 'chain_first_hit', 'chain_second_hit', 'chain_cast', 'shield_cast')
              or (kind in ('imprint', 'ice') and isinstance(event.get('receipt'), dict)
                  and event['receipt'].get('event') in ('attack', 'pro_hit'))):
            if self.bridge.owner in self.states and not self.states[self.bridge.owner]['hp']:
                raise ValueError('처치된 마키아토 공격/시전 불가')

    def finish(self):
        for recipient, state in self.states.items():
            frost = self.frost(recipient)
            vitals = self.own_vitals(recipient)
            if (self.frost_checkpoints[recipient] != self.frost_checkpoint(recipient)
                    or (frost is not None and self.amount(frost['amount']) > state['shield'])
                    or (vitals is not None and Fraction(vitals.shield) != state['shield'])):
                raise ValueError('최종 생존/보호막 원장 불일치: 외부 상태 관측 필요')
        return dict(recipients=self.states, hit_count=self.hit_count, automatic_activation=False,
                    damage_formula_confirmed=False, revival_supported=False)
