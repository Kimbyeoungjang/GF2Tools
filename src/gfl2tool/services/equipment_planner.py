"""Read-only equipment comparison using the existing CSV and verified Table fields.

Unknowns are never treated as verified zero, and proposals never change ownership.
"""
from __future__ import annotations

from decimal import Decimal
from gf2_account_import.panel_equipment import observed_affix_display
from gf2_account_import.attachment_affixes import uncalibrated_parent
from gf2_account_import.weapon_property_catalog import panel_flat_value
from .account_reference import core_stats, doll_level_stats, index, part_options, promotion_stats, helix_contribution, common_key_contribution

TABLE_VERSION = '1212770'
OBJECTIVES = {1: '공격력 (고정)', 9: '치명률', 10: '치명타 피해', 29: '공격력 (%)'}
STAT_FIELDS = {'attack': '2', 'hp': '3', 'defense': '5'}
RATIO_FIELDS = {'attack': '29', 'hp': '30', 'defense': '32'}


def _int(value, default=None):
    if type(value) is int:
        return value
    if isinstance(value, str) and value.isdecimal():
        return int(value)
    return default


def _mapping(data, key):
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def weapon_stats(payload, item_id, level):
    if (payload.get('source_table_version') != TABLE_VERSION or type(item_id) is not int
            or item_id <= 0 or type(level) is not int or not 1 <= level <= 60):
        return None
    model = index(payload, 'weapon_models').get(item_id)
    rate = index(payload, 'weapon_level_rates').get(level)
    if not model or not rate:
        return None
    props = model.get('property_raw', {})
    rates = rate.get('property_raw', {})
    if not props:
        return None
    fixed, ratio = {}, {}
    for key, field in STAT_FIELDS.items():
        value, factor = props.get(field, 0), rates.get(field)
        if type(value) is not int or type(factor) is not int or value < 0 or factor <= 0:
            return None
        fixed[key] = panel_flat_value(value, factor)
    for key, field in RATIO_FIELDS.items():
        value = props.get(field, 0)
        if type(value) is not int or value < 0:
            return None
        ratio[key] = Decimal(value) / 10
    crit, damage = props.get('9', 0), props.get('10', 0)
    if type(crit) is not int or type(damage) is not int or min(crit, damage) < 0:
        return None
    return {'fixed': fixed, 'ratio': ratio, 'crit': Decimal(crit) / 10,
            'crit_damage': Decimal(damage) / 10}


def equipped_weapon(imported, doll_id):
    if type(doll_id) is not int or doll_id <= 0:
        return None, None
    row = _mapping(imported, 'dolls').get(str(doll_id), {})
    weapons = _mapping(imported, 'weapons_by_uid')
    uid = _int(row.get('weapon_uid')) if isinstance(row, dict) else None
    matches = [(str(k), v) for k, v in weapons.items() if isinstance(v, dict)
               and _int(v.get('equipped_doll_id')) == doll_id]
    if uid is not None:
        # A contradictory direct link cannot be repaired by choosing a different
        # reverse-linked weapon. Explicit zero is not a missing observation.
        if uid > 0 and len(matches) == 1 and matches[0][0] == str(uid):
            return matches[0]
        return None, None
    # Linked doll forms may not have their own row in equipment_dolls.
    return matches[0] if len(matches) == 1 else (None, None)


def weapon_parts(imported, weapon_uid):
    if not weapon_uid:
        return []
    return [(str(uid), row) for uid, row in _mapping(imported, 'attachments_by_uid').items()
            if isinstance(row, dict) and str(row.get('weapon_uid')) == str(weapon_uid)]


def _scoring_options(row, *, assume_calibration=False):
    """Prefer validated V35/V36 observations; never fall back to raw legacy data."""
    if 'normalized_affixes' in row:
        options = row['normalized_affixes']
        count = _int(row.get('affix_count'))
        status = row.get('affix_reference_status')
        if not isinstance(options, list) or count != len(options):
            return None
        if status == 'explicit_zero' and count == 0:
            return []
        if status != 'catalog_consistent' or not 1 <= count <= 4:
            return None
        result, codes, positions = [], set(), set()
        for option in options:
            if not isinstance(option, dict) or str(option.get('uid')) != str(row.get('uid')):
                return None
            code = _int(option.get('stat_code'))
            position = _int(option.get('position'))
            if code is None or code <= 0 or code in codes or position in positions or position not in range(1, count + 1):
                return None
            codes.add(code)
            positions.add(position)
            display = observed_affix_display(option, row)
            value = display[2] if display is not None else None
            if not uncalibrated_parent(row) and (row.get('calibration_status') != 'structure_consistent_semantics_pending' or row.get('calibration_observation_source') not in ('observed', 'retained')):
                value = None
            result.append({'code': code, 'value': None if value is None else Decimal(value.numerator) / Decimal(value.denominator), 'tentative': False})
        return result
    raw = _int(row.get('packed_stats'))
    cal = _int(row.get('packed_calibration'))
    if raw is None or cal is None or not 0 <= raw < 2**64 or not 0 <= cal < 2**64:
        return None
    return part_options(row, assume_calibration=assume_calibration)


def known_part_values(row, *, assume_calibration=False):
    """Return decoded contribution and count of undetermined options."""
    totals = {code: Decimal(0) for code in OBJECTIVES}
    options = _scoring_options(row, assume_calibration=assume_calibration)
    if options is None:
        return totals, 1
    unknown = 0
    for opt in options:
        if opt['code'] not in totals or opt['value'] is None:
            unknown += 1
        else:
            totals[opt['code']] += Decimal(str(opt['value']))
    return totals, unknown


def objective_value(row, code, *, assume_calibration=False):
    """Only score the requested stat; incomplete calibration excludes the row."""
    if code not in OBJECTIVES:
        raise ValueError('unsupported objective')
    options = _scoring_options(row, assume_calibration=assume_calibration)
    if options is None:
        return None
    matches = [o for o in options if o['code'] == code]
    if any(o['value'] is None for o in matches):
        return None
    return sum((Decimal(str(o['value'])) for o in matches), Decimal(0))


def suggest_parts(payload, imported, doll_id, code, *, include_other_equipped=False,
                  include_locked=False, include_unknown_state=False, include_other_models=False, assume_calibration=False):
    """Exact per-existing-slot maximum of one known raw stat.

    By default match the full model ID and effect ID. Optional same-type
    comparisons ignore set effects. Do not add
    hypothetical empty slots, and don't recommend an item with unknown objective.
    Different slots use disjoint types; duplicate types are not guessed.
    """
    if code not in OBJECTIVES:
        raise ValueError('unsupported objective')
    result = {'rows': [], 'reason': '', 'excluded_unknown': 0, 'excluded_state': 0}
    if payload.get('source_table_version') != TABLE_VERSION:
        result['reason'] = '검증된 계정 계산 기준이 필요합니다.'
        return result
    uid, weapon = equipped_weapon(imported, doll_id)
    if not weapon:
        result['reason'] = '장착 무기 기록 없음'
        return result
    model = index(payload, 'weapon_models').get(_int(weapon.get('item_id')))
    models = index(payload, 'part_models')
    types = index(payload, 'part_types')
    if not model or not types:
        result['reason'] = '무기·파츠 유형 데이터 업데이트 필요'
        return result
    current = weapon_parts(imported, uid)
    if not current:
        result['reason'] = '현재 장착 파츠 없음. 빈 슬롯은 추정하지 않습니다.'
        return result
    groups = set()
    for old_uid, old in sorted(current, key=lambda pair: pair[0]):
        part_id = _int(old.get('part_id'))
        part = models.get(part_id, {})
        typ = types.get(part.get('part_type_id'), {})
        slot = typ.get('slot_type_raw')
        if not slot or typ.get('weapon_type_id') != model.get('weapon_type_id') or slot in groups:
            result['rows'] = []
            result['reason'] = '현재 장착 파츠의 슬롯/무기 유형을 확정할 수 없습니다.'
            return result
        groups.add(slot)
        initial = objective_value(old, code, assume_calibration=assume_calibration)
        options = []
        if initial is not None:
            options.append((initial, True, old_uid, old))
        for candidate_uid, row in _mapping(imported, 'attachments_by_uid').items():
            candidate_uid = str(candidate_uid)
            if not isinstance(row, dict) or candidate_uid == old_uid:
                continue
            if include_other_models:
                candidate_model = models.get(_int(row.get('part_id')), {})
                if candidate_model.get('part_type_id') != part.get('part_type_id'):
                    continue
            elif (_int(row.get('part_id')) != part_id or _int(old.get('effect_id')) is None
                  or _int(row.get('effect_id')) != _int(old.get('effect_id'))):
                continue
            owner = _int(row.get('weapon_uid'))
            if owner is None or owner < 0 or owner == _int(uid) or (owner and not include_other_equipped):
                continue
            state = _int(row.get('state_raw'))
            if state != 0 and not (state == 1 and include_locked) and not (state in (2, 3) and include_unknown_state):
                result['excluded_state'] += 1
                continue
            score = objective_value(row, code, assume_calibration=assume_calibration)
            if score is None:
                result['excluded_unknown'] += 1
                continue
            options.append((score, False, candidate_uid, row))
        best = max(options, key=lambda x: (x[0], x[1], x[2])) if options else None
        result['rows'].append({'slot': slot, 'name': typ.get('name_ko') or str(part_id), 'old_uid': old_uid,
                               'old_value': initial, 'new_uid': best[2] if best else None,
                               'new_value': best[0] if best else None, 'candidates': len(options),
                               'new_owner': best[3].get('weapon_uid') if best else None,
                               'same_model_effect': (best[3].get('part_id') == old.get('part_id') and best[3].get('effect_id') == old.get('effect_id')) if best else False,
                               'gain': best[0] - initial if best and initial is not None else None})
    return result


def contribution_summary(payload, imported, doll_id, level, core_level=None, promotion_stage=0, *, assume_calibration=False, helix_nodes=0, assume_common_keys=False):
    """Known components only, plus explicit omitted-source list. No final stat prediction."""
    base = doll_level_stats(payload, doll_id, level)
    uid, weapon = equipped_weapon(imported, doll_id)
    weapon_values = weapon_stats(payload, _int(weapon.get('item_id')), _int(weapon.get('level'))) if weapon else None
    core = core_stats(payload, doll_id, core_level) if core_level else None
    parts = {code: Decimal(0) for code in OBJECTIVES}
    unknown = 0
    unknown_part_models = 0
    unknown_by_code = {}
    tentative = 0
    part_rows = weapon_parts(imported, uid)
    part_available = bool(uid and 'attachments_by_uid' in imported and payload.get('source_table_version') == TABLE_VERSION)
    if part_available:
        static_parts = index(payload, 'part_models')
        for _, row in part_rows:
            if _int(row.get('part_id')) not in static_parts:
                unknown += 1
                unknown_part_models += 1
                continue
            values, missing = known_part_values(row, assume_calibration=assume_calibration)
            unknown += missing
            options = _scoring_options(row, assume_calibration=assume_calibration)
            if options is None:
                for code in OBJECTIVES:
                    unknown_by_code[code] = unknown_by_code.get(code, 0) + 1
            for option in options or []:
                if option['value'] is None or option['code'] not in OBJECTIVES:
                    code = option['code']
                    unknown_by_code[code] = unknown_by_code.get(code, 0) + 1
            tentative += sum(o['tentative'] for o in options or [])
            for code, value in values.items():
                parts[code] += value
    # Two verified emblem effects; only explicit positive ownership counts.
    items = _mapping(imported, 'items_by_id')
    emblem = {}
    if 'items_by_id' in imported and payload.get('source_table_version') == TABLE_VERSION:
        emblem = dict.fromkeys(STAT_FIELDS, 0)
        for item_id, gains in ((1500001, (1, 1, 1)), (1500002, (0, 3, 0))):
            row = items.get(str(item_id), {})
            if isinstance(row, dict) and _int(row.get('quantity'), 0) > 0:
                for key, gain in zip(STAT_FIELDS, gains):
                    emblem[key] += gain
    promotion = promotion_stats(payload, doll_id, level, promotion_stage) if promotion_stage else None
    helix = helix_contribution(payload, doll_id, helix_nodes) if helix_nodes else None
    keys = common_key_contribution(payload, imported, doll_id) if assume_common_keys else None
    return {'helix':helix, 'common_keys':keys, 'promotion': promotion, 'emblem': emblem, 'base': base, 'weapon': weapon_values, 'weapon_id': _int(weapon.get('item_id')) if weapon else None,
            'weapon_uid': uid, 'core': core, 'parts': parts if part_available else None,
            'part_count': len(part_rows) if part_available else None, 'unknown_options': unknown,
            'unknown_option_codes': unknown_by_code, 'unknown_part_models': unknown_part_models,
            'tentative_options': tentative,
            'omitted': ([label for label, value in [('승급',promotion),('뉴럴 헬릭스',helix),('공용키',keys)] if value is None]
                        + ['고유·결합키 효과', '결합도·관리실', '미확인 엠블럼 효과', '무기 돌파 효과', '조건부 효과'])}


def scenario_totals(summary, additional_fixed, additional_percent):
    """Explicit what-if calculation, not a claim of in-game final attributes."""
    if summary['base'] is None:
        return None
    output = {}
    for key in STAT_FIELDS:
        fixed = Decimal(summary['base'][key])
        ratio = Decimal(0)
        if summary['weapon']:
            fixed += summary['weapon']['fixed'][key]
            ratio += summary['weapon']['ratio'][key]
        if summary['core']:
            fixed += summary['core'][key]
        if summary.get('promotion'):
            fixed += summary['promotion']['fixed'][key]
        for section in ('helix','common_keys'):
            if summary.get(section):
                fixed += summary[section][STAT_FIELDS[key]]
                ratio += summary[section][RATIO_FIELDS[key]]
        if key == 'attack' and summary['parts'] is not None:
            fixed += summary['parts'][1]
            ratio += summary['parts'][29]
        fixed += Decimal(str(additional_fixed[key]))
        ratio += Decimal(str(additional_percent[key]))
        output[key] = fixed * (1 + ratio / 100) + Decimal(summary.get('emblem', {}).get(key, 0))
    return output


def scenario_audit(summary, additional_fixed, additional_percent):
    """Trace a hypothetical stat calculation without claiming an exact game stat.

    Independently recomputes the same explicit scenario formula per stat,
    reports marginal +1 flat/+1 percentage-point changes and missing sources.
    Missing sources are not silently reclassified as zero.
    No game state is mutated.
    """
    output = scenario_totals(summary, additional_fixed, additional_percent)
    if output is None:
        return {'values': None, 'stats': {}, 'reason': '인형 기본 레벨 수치 없음'}
    detail = {}
    for key in STAT_FIELDS:
        fixed = Decimal(summary['base'][key])
        components = {'인형 기본': fixed}
        ratio = Decimal(0)
        warnings = []
        if summary.get('weapon'):
            value = Decimal(summary['weapon']['fixed'][key])
            fixed += value
            components['무기 고정'] = value
            ratio += summary['weapon']['ratio'][key]
        else:
            warnings.append('장착 무기 수치 미반영')
        if summary.get('core'):
            value = Decimal(summary['core'][key])
            fixed += value
            components['코어 고정'] = value
        else:
            warnings.append('코어 기여 미반영')
        if summary.get('promotion'):
            value = Decimal(summary['promotion']['fixed'][key])
            fixed += value
            components['승급 (잠정)'] = value
        else:
            warnings.append('승급 기여 미반영')
        for section, title in (('helix', '헬릭스'), ('common_keys', '공용·결합키 (잠정)')):
            if summary.get(section) is not None:
                value = Decimal(summary[section][STAT_FIELDS[key]])
                fixed += value
                components[title] = value
                ratio += Decimal(summary[section][RATIO_FIELDS[key]])
            else:
                warnings.append(title + ' 기여 미반영')
        if key == 'attack':
            if summary.get('parts') is None:
                warnings.append('파츠 데이터 미확인')
            else:
                value = Decimal(summary['parts'][1])
                fixed += value
                components['파츠 고정'] = value
                ratio += Decimal(summary['parts'][29])
                if summary.get('unknown_part_models', 0):
                    warnings.append('파츠 모델 일부 미확인')
                if any(int(code) in (1,29) and count for code,count in summary.get('unknown_option_codes',{}).items()):
                    warnings.append('공격력 파츠 옵션 일부 미해독')
        elif summary.get('part_count'):
            warnings.append('체력·방어력 파츠 옵션 미반영')
        fixed += Decimal(str(additional_fixed[key]))
        ratio += Decimal(str(additional_percent[key]))
        emblems = Decimal(summary.get('emblem', {}).get(key, 0))
        actual = fixed*(1+ratio/100)+emblems
        if actual != output[key]:
            raise ValueError('공격력 산식의 구성 요소가 일치하지 않습니다')
        warnings += ['전투 조건·키 스킬·장비 효과 미반영', '합산 순서와 표시 반올림 미검증']
        detail[key] = {
            'fixed_subtotal': fixed,
            'ratio_percent': ratio,
            'emblem_outside': emblems,
            'known_formula_result': actual,
            'plus_one_flat': Decimal(1)+ratio/100,
            'plus_one_percentage_point': fixed/100,
            'alternate_emblem_inside': (fixed+emblems)*(1+ratio/100),
            'component_fixed': components,
            'warnings': list(dict.fromkeys(warnings)),
        }
    return {'values': output, 'stats': detail, 'reason': '가정 기반 부분 합산 (인게임 최종 능력치 아님)'}
