"""Replay reviewed dynamic remolding effects on the explicit team clock.

Nominal receipts are never injected into panel, damage, or observed survival.
Only a separately confirmed heal observation updates HP.
The original dynamic replay remains the authority for magnitudes and duration.
"""
from copy import deepcopy
from decimal import Decimal, localcontext

from ..combat_remolding_dynamic import dynamic_remolding_rules, replay_remolding_events
from .receipts import _int, _shape

REMOLDING_EVENTS = frozenset(('team_remolding_start', 'team_remolding_event', 'team_remolding_heal_observed'))
_STATS = {
    'eligible_received_hit': ('attack', 'max_hp'),
    'eligible_first_damage': (),
    'eligible_attack': ('attack',),
    'eligible_action_end': ('max_hp',),
    'eligible_ally_cleanse': (),
    'full_turn_elapsed': (),
    'clear_cleanse_buff': (),
}
_OUTGOING = frozenset(('eligible_first_damage', 'eligible_attack'))
_LINKED = _OUTGOING | {'eligible_received_hit'}
_NOMINAL_CHANNELS = ('reflected_fixed_damage', 'extra_stability_damage', 'self_heal', 'self_stability_recovery')


class TeamRemolding:
    def __init__(self, revision, equipment):
        self.revision = revision
        self.equipment = equipment
        self.states = {}
        self.streams = {}
        self.initial = {}
        self.receipts = {}
        self.used = set()
        self.incoming = {}
        self.heal_observations = {}
        self.rules = dynamic_remolding_rules()

    def observe_damage(self, info, turn):
        self.incoming[info['occurrence']] = (info['unit_id'], turn)

    def _replay(self, unit, initial, events):
        return replay_remolding_events(revision=self.revision,
                                       rolled_option_ids=self.equipment.loadouts[unit]['rolled_option_ids'],
                                       initial=initial, events=events)

    def apply(self, e, turn, hit_ids, survival):
        n = e['occurrence']
        unit = _int(e.get('unit_id'), 1, 1000000, '리몰딩 장착 인형')
        common = ('event', 'occurrence', 'unit_id')
        if unit not in self.equipment.loadouts:
            raise ValueError('동적 리몰딩은 장비 등록 필요')
        if e['event'] == 'team_remolding_start':
            _shape(e, common + ('initial',))
            if (unit in self.states or any(r['hit']['attacker_id'] == unit for r in hit_ids.values()) or
                    any(u == unit for u, _ in self.incoming.values())):
                raise ValueError('첫 피해 관측 전 동적 리몰딩 1회 등록 필요')
            state = self._replay(unit, e['initial'], [])
            if not state['effective_option_ids']:
                raise ValueError('등록 장비에 검토된 동적 리몰딩 없음')
            self.initial[unit] = deepcopy(e['initial'])
            self.states[unit] = state
            self.streams[unit] = []
            self.receipts[unit] = []
            return dict(unit_id=unit, initial_conversion=deepcopy(state['initial_conversion']),
                        effective_option_ids=state['effective_option_ids'][:])
        if e['event'] == 'team_remolding_heal_observed':
            _shape(e, common + ('receipt_occurrence', 'hp_recovered', 'confirmed_no_overlap'))
            source = _int(e['receipt_occurrence'], 1, n-1, '리몰딩 치료 원인')
            origin = next((row for row in self.receipts.get(unit, []) if row['occurrence'] == source), None)
            if (not turn or origin is None or origin['turn'] != turn or source in self.heal_observations or
                    e['confirmed_no_overlap'] is not True or not any(
                        effect['channel'] == 'self_heal' and effect['amount'] > 0 for effect in origin['effects'])):
                raise ValueError('같은 턴의 미처리 리몰딩 치료 및 중복 없음 확인 필요')
            change = survival.apply_remolding_heal(unit, e['hp_recovered'])
            observation = dict(occurrence=n, receipt_occurrence=source, **change)
            self.heal_observations[source] = observation
            return dict(unit_id=unit, observed_change=deepcopy(observation))
        trigger = e.get('trigger')
        if not isinstance(trigger, str) or trigger not in _STATS:
            raise ValueError('검토된 동적 리몰딩 이벤트 필요')
        _shape(e, common + ('trigger', 'confirmed_eligible') + _STATS[trigger] +
               (('source_occurrence',) if trigger in _LINKED else ()))
        if unit not in self.states or not turn or e['confirmed_eligible'] is not True:
            raise ValueError('초기 등록·턴·명시적 발동 확인 필요')
        active_events = {self.rules[oid]['event'] for oid in self.states[unit]['effective_option_ids']}
        if trigger not in active_events and not (trigger in ('full_turn_elapsed', 'clear_cleanse_buff') and
                                                  'eligible_ally_cleanse' in active_events):
            raise ValueError('장착된 동적 리몰딩과 발동 종류 불일치')
        source = None
        if trigger in _LINKED:
            source = _int(e['source_occurrence'], 1, n-1, '리몰딩 원인 이벤트')
            if trigger in _OUTGOING:
                origin = hit_ids.get(source)
                valid = origin is not None and origin['turn'] == turn and origin['hit']['attacker_id'] == unit
            else:
                valid = self.incoming.get(source) == (unit, turn)
            if not valid or (unit, trigger, source) in self.used:
                raise ValueError('같은 턴의 미처리 장착자 피해 원인 필요')
        elif trigger.startswith('eligible_') and unit in survival.allies and survival.allies[unit]['hp'] == 0:
            raise ValueError('관측 사망 인형의 신규 발동 미지원')
        event = dict(event=trigger, turn=turn, **{k:e[k] for k in _STATS[trigger]})
        stream = self.streams[unit] + [event]
        state = self._replay(unit, self.initial[unit], stream)
        record = dict(occurrence=n, source_occurrence=source,
                      basis=deepcopy({k:e[k] for k in _STATS[trigger]}), **state['events'][-1])
        if trigger in _OUTGOING:
            record['target_id'] = hit_ids[source]['hit']['target_id']
        if source is not None:
            self.used.add((unit, trigger, source))
        self.streams[unit] = stream
        self.states[unit] = state
        self.receipts[unit].append(record)
        return dict(unit_id=unit, receipt=deepcopy(record))

    def result(self):
        result = {}
        with localcontext() as ctx:
            ctx.prec = 256
            for unit, state in self.states.items():
                totals = dict.fromkeys(_NOMINAL_CHANNELS, Decimal(0))
                for row in self.receipts[unit]:
                    for effect in row['effects']:
                        if effect['channel'] in totals:
                            totals[effect['channel']] += effect['amount']
                result[unit] = dict(initial_conversion=state['initial_conversion'],
                                    effective_option_ids=state['effective_option_ids'],
                                    excluded_option_ids=state['excluded_option_ids'],
                                    receipts=self.receipts[unit], nominal_totals=totals,
                                    heal_observations=[self.heal_observations[r['occurrence']] for r in self.receipts[unit]
                                                       if r['occurrence'] in self.heal_observations],
                                    cleanse_buff_remaining=self.receipts[unit][-1]['cleanse_buff_remaining_after'] if self.receipts[unit] else 0,
                                    cleanse_buff_percent=self.receipts[unit][-1]['cleanse_buff_percent_after'] if self.receipts[unit] else Decimal(0))
        return {'team_dynamic_remolding_states': result}
