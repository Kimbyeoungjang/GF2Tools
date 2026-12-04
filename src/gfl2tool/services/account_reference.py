"""Validated local static reference and read-only legacy CSV projections."""
from __future__ import annotations
from collections import Counter
from decimal import Decimal
SECTIONS = ('items', 'part_models', 'part_types', 'weapon_models', 'weapon_level_rates', 'doll_base_properties', 'doll_level_rates', 'doll_class_stages', 'mind_grades', 'helix_nodes', 'helix_bonuses', 'common_key_properties', 'combined_key_properties', 'control_room_levels', 'control_room_sync_levels', 'love_key_levels', 'core_links', 'cores', 'core_levels', 'phenomena', 'love_levels', 'support_normal', 'support_slots', 'support_special', 'support_units', 'support_levels', 'support_stages', 'support_attributes', 'ai_strategies', 'ai_movements', 'ai_conditions', 'ai_target_rules', 'skill_names')

def empty_reference():
    return {'schema_version': 1, 'source_table_version': '', 'count': 0, **{s: [] for s in SECTIONS}}

def validate_account_reference(payload):
    if not isinstance(payload, dict) or payload.get('schema_version') != 1 or (not isinstance(payload.get('source_table_version'), str)):
        raise ValueError('정적 계정 기준 데이터 형식 오류')
    if not isinstance(payload.get('items'), list) or payload.get('count') != len(payload['items']):
        raise ValueError('정적 아이템 수량 오류')
    for name in SECTIONS:
        rows = payload.get(name, [])
        if not isinstance(rows, list):
            raise ValueError(f'{name}: 배열 필요')
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] <= 0 or (row['id'] in seen):
                raise ValueError(f'{name}: ID 오류')
            seen.add(row['id'])
    limit = payload.get('ai_condition_limit')
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 1000):
        raise ValueError('AI 조건 설정 상한이 유효하지 않습니다.')
    return payload

def index(payload, section):
    return {r['id']: r for r in payload.get(section, []) if isinstance(r, dict) and type(r.get('id')) is int}

def gift_links(payload, affinity_items):
    by_name = {a.name: a.base for a in affinity_items}
    matches = {}
    for row in payload.get('items', []):
        name = row.get('name_ko')
        base = row.get('gift_base')
        if name in by_name and base == by_name[name]:
            matches.setdefault(name, []).append(row['id'])
    return {name: ids[0] for name, ids in matches.items() if len(ids) == 1}

def equipped_key_counts(dolls, owned):
    """Count physical equipped keys, not deduplicated model IDs. Missing UID not zero."""
    counts = Counter()
    seen = set()
    unresolved = 0
    for row in dolls.values():
        if not isinstance(row, dict):
            continue
        for uid in row.get('common_key_uids') or []:
            key = str(uid)
            if key in seen:
                continue
            seen.add(key)
            r = owned.get(key)
            if isinstance(r, dict) and type(r.get('key_id')) is int and (r['key_id'] > 0):
                counts[r['key_id']] += 1
            else:
                unresolved += 1
    return (counts, unresolved)

def lock_label(value):
    return {0: '잠금 해제', 1: '잠금', 2: '미확인 (2)', 3: '미확인 (3)'}.get(value, '미확인')

def part_options(row, *, assume_calibration=False):
    """16-bit slots (low byte roll, high byte option). Only calibrated endpoints verified.
    Return an unknown value for unsupported option/calibration, never a fake zero.
    """
    try:
        raw = int(row['packed_stats'])
        calibration = int(row['packed_calibration'])
        if not 0 <= raw < 2 ** 64 or not 0 <= calibration < 2 ** 64:
            return []
    except (TypeError, ValueError, KeyError):
        return []
    labels = {1: ('공격력', 1), 9: ('치명률', 10), 10: ('치명타 피해', 10), 29: ('공격력', 10)}
    result = []
    for slot in range(4):
        word = raw >> slot * 16 & 65535
        cal = calibration >> slot * 16 & 65535
        if not word:
            continue
        code, roll = (word >> 8, word & 255)
        name, div = labels.get(code, (f'옵션 {code}', None))
        factor = {0: 1, 6100: 3}.get(cal)
        tentative = False
        # Hypothesis: bit 12 is an independent flag; low 12 bits hold
        # a per-mille bonus. Only the observed grid is accepted. No rounding
        # to an in-game display value is assumed.
        if factor is None and assume_calibration and cal & ~0x1fff == 0:
            amount = cal & 0xfff
            if 0 <= amount <= 2000 and amount % 100 == 0:
                factor = (1000 + amount) / 1000
                tentative = True
        if factor is not None and div is not None:
            value = float(Decimal(roll) * Decimal(str(factor)) / Decimal(div))
        else:
            value = None
        result.append({'slot': slot, 'code': code, 'roll': roll, 'calibration': cal, 'name': name, 'value': value, 'percent': div == 10, 'tentative': tentative and value is not None})
    return result

def core_stats(payload, doll_id, level):
    link = index(payload, 'core_links').get(doll_id)
    core = index(payload, 'cores').get(link['core_id']) if link else None
    rates = index(payload, 'core_levels').get(level)
    if not core or not rates:
        return None
    out = {}
    for key in ('attack', 'hp', 'defense'):
        base = core.get(key)
        rate = rates.get(key + '_per_mille')
        if type(base) is not int or type(rate) is not int or base < 0 or (rate < 0):
            return None
        out[key] = (base * rate + 999) // 1000
    return out

def doll_level_stats(payload, doll_id, level):
    from gf2_account_import.doll_stat_catalog import panel_growth_fixed
    if (type(doll_id) is not int or doll_id <= 0 or type(level) is not int
            or not 1 <= level <= 60):
        return None
    row = index(payload, 'doll_base_properties').get(doll_id)
    rates = index(payload, 'doll_level_rates').get(level)
    if not row or not rates:
        return None
    output = {}
    for name, f in [('attack', '2'), ('hp', '3'), ('defense', '5')]:
        base = row.get('property_raw', {}).get(f)
        rate = rates.get('property_raw', {}).get(f)
        if type(base) is not int or type(rate) is not int or base < 0 or rate <= 0:
            return None
        output[name] = panel_growth_fixed(base, rate)
    return output

def promotion_stats(payload, doll_id, level, stage):
    """Tentative cumulative class bonus; -1 selects the minimum level-compatible stage.

    The CSV rank is mind strengthening, not class promotion. Stage selection is
    always hypothetical or user-specified; level-cap boundaries remain ambiguous.
    """
    if payload.get('source_table_version') != '1212770' or type(level) is not int or not 1 <= level <= 60:
        return None
    if type(stage) is not int or stage not in (-1, 1, 2, 3, 4, 5):
        return None
    doll = index(payload, 'doll_base_properties').get(doll_id)
    group = doll.get('class_group_id') if doll else None
    if type(group) is not int:
        return None
    rows = sorted((r for r in payload.get('doll_class_stages', []) if r.get('class_group_id') == group),
                  key=lambda r: r.get('stage', 0))
    caps = [20, 30, 40, 50, 60]
    if [r.get('stage') for r in rows] != list(range(1, 6)) or [r.get('level_cap') for r in rows] != caps:
        return None
    minimum = next(i for i, cap in enumerate(caps, 1) if level <= cap)
    chosen = minimum if stage == -1 else stage
    if chosen < minimum:
        return None
    # Stage 1 explicitly references the empty sentinel PropertyData row.
    if rows[0].get('property_id') != 99999999 or rows[0].get('property_raw') != {}:
        return None
    totals = dict.fromkeys(('attack','hp','defense'), 0)
    for row in rows[1:chosen]:
        props = row.get('property_raw')
        if not isinstance(props, dict) or any(type(props.get(k)) is not int or props[k] < 0 for k in ('2','3','5')):
            return None
        for name, key in (('attack','2'),('hp','3'),('defense','5')):
            totals[name] += props[key]
    return {'stage': chosen, 'inferred': stage == -1, 'fixed': totals}


def phenomena_for_doll(payload, doll_id):
    link = index(payload, 'core_links').get(doll_id)
    c = index(payload, 'cores').get(link['core_id']) if link else None
    rows = index(payload, 'phenomena')
    return [(level, rows[i]) for level, i in zip((1, 10, 20, 30, 45, 60), c.get('phenomenon_ids', [])) if i in rows] if c else []

def support_base(payload, level):
    if not 1 <= level <= 60:
        return None
    rows = index(payload, 'support_levels')
    if not all((i in rows for i in range(1, level + 1))):
        return None
    capacity = 54
    attrs = [20] * 6
    for i in range(2, level + 1):
        row = rows[i]
        cap = row.get('capacity_add')
        attr = row.get('attribute_id')
        add = row.get('attribute_add')
        if type(cap) is int:
            capacity += cap
        elif type(attr) is int and 1 <= attr <= 6 and (type(add) is int):
            attrs[attr - 1] += add
        else:
            return None
    return {'capacity': capacity, 'attributes': attrs, 'next_required': rows[level].get('next_required') if level < 60 else None}

def support_stage(payload, model, level):
    if not 1 <= level <= 6:
        return None
    rows = [r for r in payload.get('support_stages', []) if r.get('model_id') == model and r.get('stage_index') == level - 1]
    return rows[0] if len(rows) == 1 else None


def helix_contribution(payload, doll_id, count):
    """Manual first N base nodes; highest satisfied pair bonus, not sum of tiers."""
    if payload.get('source_table_version') != '1212770' or type(count) is not int or not 0 <= count <= 6:
        return None
    nodes=sorted((r for r in payload.get('helix_nodes',[]) if r.get('doll_id')==doll_id),key=lambda r:r.get('node_index',0))
    bonuses=sorted(payload.get('helix_bonuses',[]),key=lambda r:r.get('required_nodes',0))
    if [r.get('node_index') for r in nodes]!=list(range(1,7)) or [r.get('required_nodes') for r in bonuses]!=[2,4,6]:
        return None
    eligible=[r for r in bonuses if r['required_nodes']<=count]
    return _property_sum(nodes[:count]+eligible[-1:])


def _property_sum(rows):
    result={k:Decimal(0) for k in ('2','3','5','9','10','29','30','32')}
    for row in rows:
        props=row.get('property_raw')
        if not isinstance(props,dict) or any(k not in result or type(v) is not int or v<0 for k,v in props.items()):
            return None
        for key,v in props.items():
            result[key]+=Decimal(v) if key in ('2','3','5') else Decimal(v)/10
    return result


def instance_key_properties(static_row, key):
    """Decode physical-key properties, keeping unverified affected fields null.

    Legacy imports without enhancement observations retain their historical
    base-only preview. Normalized observations must not silently fall back to
    base stats when enhancement data is incomplete or unsupported.
    """
    from gf2_account_import.panel_equipment import AFFIX_MAP, observed_key_overlay
    if not isinstance(key, dict) or not isinstance(static_row, dict):
        return None
    base = static_row.get('property_raw')
    if _property_sum([static_row]) is None:
        return None
    if 'evolution_observation_status' not in key:
        return _property_sum([static_row])
    status = key['evolution_observation_status']
    if status in ('field_absent', 'explicit_zero'):
        return _property_sum([static_row])
    if status != 'structure_candidate' or str(key.get('key_type')) != '2':
        return None
    try:
        count = int(key['evolution_option_count_candidate'])
        if not 1 <= count <= 3:
            return None
        raw = {int(k): v for k, v in base.items()}
        extra = {}
        for i in range(1, count + 1):
            code = int(key[f'evolution_stat_code_{i}'])
            stage = int(key[f'evolution_stage_candidate_{i}'])
            field, unit, _ = AFFIX_MAP[code]
            if unit != 'percentage_points' or field in extra or not 1 <= stage <= 10:
                return None
            extra[field] = stage * 5
        scenario = {'base': raw, 'max_stage_overlay_candidate': raw | extra}
        normalized = {**key, 'key_id': str(key['key_id'])}
        if observed_key_overlay(normalized, scenario):
            return _property_sum([{'property_raw': {str(k): v for k, v in (raw | extra).items()}}])
        values = _property_sum([static_row])
        for field in extra:
            values[str(field)] = None
        return values
    except (KeyError, TypeError, ValueError):
        return None


def common_key_contribution(payload, imported, doll_id):
    """Physical key totals for explicit scenarios; never substitute an unknown enhancement."""
    if payload.get('source_table_version')!='1212770' or not payload.get('common_key_properties'):
        return None
    dolls = imported.get('dolls')
    keys = imported.get('common_keys_by_uid')
    row=dolls.get(str(doll_id)) if isinstance(dolls,dict) else None
    if not isinstance(row,dict) or row.get('common_uids_observed') is False or not isinstance(keys,dict) or not isinstance(row.get('common_key_uids'),list):
        return None
    uids=[str(x) for x in row['common_key_uids']]
    if len(set(uids))!=len(uids) or len(uids)>3:
        return None
    static = {**index(payload, 'common_key_properties'), **index(payload, 'combined_key_properties')}
    totals = _property_sum([])
    for uid in uids:
        key=keys.get(uid)
        if isinstance(key, dict) and str(key.get('key_type', '2')) != '2':
            return None
        values=instance_key_properties(static.get(key.get('key_id')), key) if isinstance(key,dict) else None
        if values is None or any(v is None for v in values.values()):
            return None
        for field, value in values.items():
            totals[field] += value
    return totals


def progression_reference(payload, section, level):
    """Return static progression records, never account progression or combat bonuses."""
    if payload.get('source_table_version') != '1212770' or section not in (
            'control_room_levels', 'control_room_sync_levels', 'love_key_levels'):
        return None
    if type(level) is not int or level < 1:
        return None
    return index(payload, section).get(level)
