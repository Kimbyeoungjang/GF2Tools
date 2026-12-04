"""Read-only calculator inputs from the same validated Exporter session."""
from __future__ import annotations

from ..affinity import level_requirements, stage_capacity
from ..cooking import LEVEL_BASE_POINTS, LEVEL_STAGE_CAPACITY

# KR ItemData category 173, confirmed by localized name and icon sequence.
# The other item named 토마토 (1690104) is not a cooking ingredient.
INGREDIENT_IDS = dict(zip((
    '합성 어육', '합성 짐승고기', '합성 새고기', '백미', '밀', '고구마',
    '온실 채소', '온실 오이', '온실 파프리카', '토마토', '양파',
), range(1731001, 1731012)))
# Verified against ItemData IDs and localized names in table.1216453.10.
# External recipe source IDs are NOT game item IDs.
PERMANENT_DISH_ITEMS = {
    '연소 보너스': (1741033, '피망 고기 꼬치'),
    '방어력': (1741006, '닭강정'),
    '물리 보너스': (1741027, '저칼로리 고구마 롤'),
    '탁류 보너스': (1741035, '육채 무침'),
    '빙결 보너스': (1741036, '마라지딩'),
    '전도 보너스': (1741042, '피망 두부 만두'),
    '체력': (1741012, '원조 고구마 빵'),
    '산성 보너스': (1741045, '산초향 고구마 빵'),
    '공격력': (1741018, '피망 볶음'),
    '모든 위상 속성 보너스': (1741056, '새콤달콤 모둠 요리'),
}
ELEMENT_FOOD_GROUPS = { '물리 보너스': 0, '연소 보너스': 1, '빙결 보너스': 3,
                        '산성 보너스': 4, '전도 보너스': 2, '탁류 보너스': 5,
                        '모든 위상 속성 보너스': 31 }
BASIC_FOOD = {'공격력': 'attack', '방어력': 'defense', '체력': 'hp'}


def _uint(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value)
    return None


def affinity_state(session, doll_id):
    """Return a level/bar pair only from a consistent observed cumulative XP."""
    if not session:
        return None
    row = next((r for r in session['rows'].get('doll_progress.csv', ())
                if _uint(r.get('doll_id')) == doll_id), None)
    if row is None or row.get('affinity_reference_status') != 'threshold_consistent':
        return None
    level = _uint(row.get('affinity_level'))
    xp = _uint(row.get('affinity_cumulative_xp'))
    if level not in range(1, 10) or xp is None:
        return None
    minimum = sum(level_requirements()[i] for i in range(1, level))
    progress = xp - minimum if level != 9 else 0
    if xp < minimum or not 0 <= progress <= stage_capacity(level):
        return None
    result = session['panel']['private_results'].get(doll_id, {})
    gate = result.get('affinity_gate_candidate') or {}
    flag = session.get('calculator_states', {}).get(doll_id, {}).get('oath_candidate')
    oath = None
    if gate.get('status') != 'conflict':
        if flag is True or level > 5:
            oath = True
        elif flag is False and gate.get('vowed_candidate') is False:
            oath = False
    return {'level': level, 'progress': progress, 'xp': xp, 'oath': oath}


def allowed_food_effects(doll_id):
    """Basic food plus the single static model-specific elemental food group."""
    from gf2_account_import.panel_references import read_doll_food_groups
    group = read_doll_food_groups().get(doll_id)
    return frozenset(BASIC_FOOD) | frozenset(
        name for name, code in ELEMENT_FOOD_GROUPS.items() if group and code == group[0])


def food_state(session, doll_id, effect):
    """Translate observed cumulative food XP, not guessed dish counts."""
    if not session:
        return None
    result = session['panel']['private_results'].get(doll_id, {})
    packed = result.get('food_state_candidate') or {}
    if not packed or packed.get('status') == 'unavailable':
        return None
    name = BASIC_FOOD.get(effect)
    if name:
        xp = packed.get(name + '_xp')
    else:
        group = ELEMENT_FOOD_GROUPS.get(effect)
        projected = result.get('element_food_candidate') or {}
        # The single element byte belongs to the doll's own group; it is
        # not evidence of separately consumed all-element dishes.
        if group is None or projected.get('group_candidate') != group:
            return None
        xp = packed.get('element_xp')
    if packed.get('unmapped_nonzero'):
        return None
    if packed.get('initial_zero_corroborated') is True:
        xp = 0
    if type(xp) is not int or not 0 <= xp <= 50:
        return None
    level = sum(xp >= threshold for threshold in LEVEL_BASE_POINTS[1:])
    progress = xp - LEVEL_BASE_POINTS[level]
    if not 0 <= progress <= LEVEL_STAGE_CAPACITY[level]:
        return None
    return {'level': level, 'progress': progress, 'xp': xp}


def observed_item_rows(session):
    """Use only observed integer quantities from the validated capture.

    Ambiguous duplicates are omitted, not silently resolved by row order.
    """
    result = {}
    seen = set()
    if not session:
        return result
    for row in session['rows'].get('items.csv', ()):
        item_id = _uint(row.get('item_id'))
        if not item_id:
            continue
        key = str(item_id)
        if key in seen:
            result.pop(key, None)
            continue
        seen.add(key)
        quantity = _uint(row.get('quantity'))
        if quantity is not None:
            result[key] = {**row, 'item_id': item_id, 'quantity': quantity}
    return result


def ingredient_stock(session):
    """Unknown/missing records stay unknown, even in a partly observed capture."""
    index = observed_item_rows(session)
    return {name: index.get(str(item_id), {}).get('quantity')
            for name, item_id in INGREDIENT_IDS.items()}


def possible_cook_count(ingredients, stock):
    from collections import Counter
    amounts = Counter(ingredients)
    if not amounts or any(stock.get(name) is None for name in amounts):
        return None
    return min(stock[name] // count for name, count in amounts.items())
