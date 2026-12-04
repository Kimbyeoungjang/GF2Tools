"""Explicit callback panel binding: final-state legacy or opt-in pre-buff panel."""
from ..combat_formula_research import _number
from ..combat_scenarios import _panel
from .observed_attack_damage import CONTEXT_FIELDS
from .receipts import _shape

CALLBACK_EVENTS = ('peritya_callback_observed', 'doll_callback_observed', 'status_callback_observed')
CALLBACK_MODE = 'confirmed_static_callbacks'


def callback_records(node):
    """Traverse only typed callback events, including Tololo's followup templates."""
    if isinstance(node, list):
        for item in node:
            yield from callback_records(item)
    elif isinstance(node, dict):
        if node.get('event') in CALLBACK_EVENTS:
            yield node
        else:
            for item in node.values():
                yield from callback_records(item)


def callback_panel(row):
    ctx = row.get('damage_context')
    _shape(ctx, CONTEXT_FIELDS)
    return _panel(dict(attack=row.get('effective_attack'),
                       crit_rate=ctx['crit_rate_percent'],
                       crit_damage=ctx['crit_damage_percent']))


def bind_callback_panel(row, panel, *, allow_null=False):
    """Fill from a caller-confirmed static (or pre-buff) panel, rejecting conflicting values.

    Other damage-context fields are not touched. This deliberately does not
    infer that a battle buff, equipment effect or trigger is invariant.
    """
    ctx = row.get('damage_context')
    _shape(ctx, CONTEXT_FIELDS)
    target = _panel(panel)
    fields = ((row, 'effective_attack', 'attack'),
              (ctx, 'crit_rate_percent', 'crit_rate'),
              (ctx, 'crit_damage_percent', 'crit_damage'))
    for record, field, stat in fields:
        value = record.get(field)
        if field not in record or (value is None and not allow_null):
            raise ValueError('후속 공격 패널 명시값 필요')
        if value is not None and _number(value, field) != target[stat]:
            raise ValueError('후속 공격 관측값과 기준 패널 불일치')
    replace_callback_panel(row, panel)


def replace_callback_panel(row, panel):
    if 'reference_bases' in row:
        raise ValueError('후속 공격 참조 기준 능력치의 패널 자동 교체 미지원')
    target = _panel(panel)
    row['effective_attack'] = str(target['attack'])
    row['damage_context']['crit_rate_percent'] = str(target['crit_rate'])
    row['damage_context']['crit_damage_percent'] = str(target['crit_damage'])
