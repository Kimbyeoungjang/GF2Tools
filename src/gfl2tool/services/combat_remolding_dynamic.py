"""Explicit dynamic remolding trait replay, not inferred combat execution.

Event names assert eligibility. Values are unrounded nominal magnitudes, not
actual HP/stability deltas; no heal amplification, mitigation or turn engine.
Initial conversions use independent initial inputs, never feed one into another.
"""
from copy import deepcopy
from decimal import Decimal, localcontext

from .combat_effect_rules import REVISION
from .combat_formula_research import _number
from .combat_remolding_effects import aggregate_remolding_option_ids

_RULES = {}


def _register(group, amounts, event, channel, units, **extra):
    for level, amount in enumerate(amounts, 1):
        _RULES[group * 100 + level] = dict(event=event, channel=channel,
                                         amount=amount, units=units, **extra)


_register(21011, (20, 40, 60), 'eligible_received_hit', 'reflected_fixed_damage', 'permille_max_hp', cap='current_attack')
_register(22009, (1, 2), 'eligible_first_damage', 'extra_stability_damage', 'points', once_per_turn=True)
_register(22011, (20, 40, 60), 'eligible_attack', 'self_heal', 'permille_attack')
_register(23007, (2, 4, 6, 8, 10), 'initial', 'flat_attack', 'permille_initial_max_hp')
_register(23008, (2, 4, 6, 8, 10), 'initial', 'flat_max_hp', 'permille_initial_attack')
_register(23009, (1, 2), 'eligible_action_end', 'self_stability_recovery', 'points', once_per_turn=True)
_register(23010, (5, 10, 15), 'eligible_action_end', 'self_heal', 'permille_max_hp', once_per_turn=True)
_register(23011, (10, 20, 30), 'eligible_ally_cleanse', 'attack_and_max_hp_bonus', 'permille', duration_full_turns=2)


def dynamic_remolding_rules():
    return deepcopy(_RULES)


def _stat(value, name):
    number = _number(value, name)
    if number < 0:
        raise ValueError(f'{name}: 음수 불가')
    return number


def replay_remolding_events(*, revision, rolled_option_ids, initial, events):
    """Replay explicitly confirmed events; no mutation of account or HP.

    A monotonic caller-supplied whole-turn ID gates once-per-turn effects.
    A separate explicit full_turn_elapsed event controls buff expiration.
    Current attack/HP on relevant events are supplied independently. No
    assertion that an arbitrary attack, cleanse or hit satisfies game filters.
    """
    if revision != REVISION:
        raise ValueError('리몰딩 참조 리비전 오류')
    rows = aggregate_remolding_option_ids(rolled_option_ids)
    active = {r['option_id']: _RULES[r['option_id']] for r in rows if r['option_id'] in _RULES}
    if not isinstance(initial, dict) or set(initial) != {'attack', 'max_hp'}:
        raise ValueError('초기 공격력 및 최대 체력 필요')
    attack = _stat(initial['attack'], '초기 공격력')
    hp = _stat(initial['max_hp'], '초기 최대 체력')
    if attack <= 0 or hp <= 0:
        raise ValueError('초기 능력치는 양수 필요')
    if not isinstance(events, list) or len(events) > 256:
        raise ValueError('명시적 이벤트는 최대 256개')
    event_fields = {
        'eligible_received_hit': {'attack', 'max_hp'},
        'eligible_first_damage': set(), 'eligible_attack': {'attack'},
        'eligible_action_end': {'max_hp'}, 'eligible_ally_cleanse': set(),
        'full_turn_elapsed': set(), 'clear_cleanse_buff': set(),
    }
    with localcontext() as ctx:
        ctx.prec = 256
        conversions = {'flat_attack': Decimal(0), 'flat_max_hp': Decimal(0)}
        for rule in active.values():
            if rule['event'] == 'initial':
                source = hp if rule['units'] == 'permille_initial_max_hp' else attack
                conversions[rule['channel']] += source * rule['amount'] / 1000
        turn = -1
        used = set()
        remaining = 0
        buff_amount = next((r['amount'] for r in active.values() if r['event'] == 'eligible_ally_cleanse'), 0)
        traces = []
        for event in events:
            if not isinstance(event, dict) or not {'event', 'turn'} <= set(event):
                raise ValueError('이벤트 및 전체턴 ID 필요')
            kind, current_turn = event['event'], event['turn']
            if not isinstance(kind, str) or kind not in event_fields or set(event) != {'event', 'turn'} | event_fields[kind]:
                raise ValueError('이벤트 종류 또는 입력 형식 오류')
            if type(current_turn) is not int or not 0 <= current_turn <= 99999 or current_turn < turn:
                raise ValueError('전체턴 ID는 비감소 정수 필요')
            if current_turn != turn:
                used = set()
                turn = current_turn
            stats = {k: _stat(event[k], k) for k in event_fields[kind]}
            before = remaining
            applied, skipped = [], []
            if kind == 'full_turn_elapsed':
                if kind in used:
                    raise ValueError('같은 전체턴의 경과 이벤트 중복')
                used.add(kind)
                remaining = max(0, remaining - 1)
            elif kind == 'clear_cleanse_buff':
                remaining = 0
            for oid, rule in active.items():
                if rule['event'] != kind:
                    continue
                if rule.get('once_per_turn') and oid in used:
                    skipped.append(oid)
                    continue
                if rule.get('once_per_turn'):
                    used.add(oid)
                amount = Decimal(rule['amount'])
                units = rule['units']
                if units == 'permille_attack':
                    amount = stats['attack'] * amount / 1000
                elif units == 'permille_max_hp':
                    amount = stats['max_hp'] * amount / 1000
                    if rule.get('cap') == 'current_attack':
                        amount = min(amount, stats['attack'])
                elif units == 'permille':
                    remaining = rule['duration_full_turns']
                    amount /= 10
                applied.append({'option_id': oid, 'channel': rule['channel'], 'amount': amount})
            traces.append({'event': kind, 'turn': turn, 'effects': applied, 'once_per_turn_skipped': skipped,
                           'cleanse_buff_remaining_before': before, 'cleanse_buff_remaining_after': remaining,
                           'cleanse_buff_percent_after': Decimal(buff_amount if remaining else 0) / 10})
    return {'revision': revision, 'effective_option_ids': sorted(active),
            'excluded_option_ids': [r['option_id'] for r in rows if r['option_id'] not in active],
            'initial_conversion': conversions, 'events': traces,
            'scope': 'confirmed eligible events only; raw magnitudes, no rounding, HP/stability mutation, panel rebasing, inferred eligibility or automatic turn timing'}
