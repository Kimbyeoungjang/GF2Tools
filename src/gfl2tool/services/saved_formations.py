"""Saved V35 formations: exact positions and read-only captured equipment/strategy.

All input comes from the validated CSV session, never current equipment inference.
"""
from __future__ import annotations

from collections import defaultdict


def group_names(rows):
    """Identical name projection for old RC1/RC2 and new imports."""
    names = {}
    used = set()
    for row in rows:
        position = str(row['formation_position'])
        base = row['formation_name'].strip() or f'제대 {position}'
        name = base
        serial = 1
        while name in used:
            serial += 1
            name = f'{base} ({serial})'
        used.add(name)
        names[position] = name
    return names


def saved_formations(rows):
    """Build one snapshot per group; retain empty positions and raw CSV values."""
    names = group_names(rows.get('formation_saved_groups.csv', []))
    result = {key: {'name': name, 'position': int(key), 'slots': []} for key, name in names.items()}
    for raw in rows.get('formation_saved_groups.csv', []):
        result[str(raw['formation_position'])]['source_name'] = raw['formation_name']
    by_slot = defaultdict(dict)
    inventories = {kind: {str(r['uid']): r for r in rows.get(file, [])} for kind, file in (
        ('weapon', 'weapons.csv'), ('attachment', 'attachments.csv'), ('common_key', 'common_keys.csv'),
        ('remolding', 'remolding_details.csv'))}
    for field, file, order in (
        ('equipment', 'formation_slot_equipment_refs.csv', ('source_field', 'reference_position')),
        ('keys', 'formation_slot_key_ids.csv', ('key_kind', 'key_position')),
        ('variants', 'formation_slot_skill_variants.csv', ('variant_position',)),
        ('skills', 'formation_slot_skills.csv', ('variant_position', 'skill_position')),
    ):
        grouped = defaultdict(list)
        for raw in rows.get(file, []):
            row = dict(raw)
            if field == 'equipment' and row.get('reference_status') == 'verified':
                kind = row['reference_kind']
                item = inventories.get(kind, {}).get(str(row['uid']), {})
                model_field = {'attachment':'part_id', 'common_key':'key_id', 'remolding':'model_id'}.get(kind)
                if model_field and item.get(model_field):
                    row['observed_model_id'] = item[model_field]
            grouped[str(row['formation_position']), str(row['slot_position'])].append(row)
        for key, group in grouped.items():
            by_slot[key][field] = sorted(group, key=lambda r: tuple(int(r[k]) if k.endswith('position') else r[k] for k in order))
    for raw in rows.get('formation_slots.csv', []):
        row = dict(raw)
        key = str(row['formation_position']), str(row['slot_position'])
        weapon = inventories['weapon'].get(str(row.get('weapon_uid')), {})
        if row.get('weapon_reference_status') == 'verified' and weapon.get('item_id'):
            row['weapon_model_id'] = weapon['item_id']
        for field in ('equipment', 'keys', 'variants', 'skills'):
            row[field] = by_slot[key].get(field, [])
        result[key[0]]['slots'].append(row)
    for group in result.values():
        group['slots'].sort(key=lambda r: int(r['slot_position']))
    return result


def match_saved_formations(db_rows, session):
    """Bind archive groups to the entire current legacy projection, not name alone."""
    if session is None:
        return {}
    snapshots = saved_formations(session['rows'])
    by_name = {g['name']: g for g in snapshots.values()}
    if len(db_rows) != len(by_name) or {r['name'] for r in db_rows} != set(by_name):
        return {}
    result = {}
    for row in db_rows:
        group = by_name[row['name']]
        occupied = [s for s in group['slots'] if int(s['doll_id'] or 0) > 0]
        if [int(m['doll_id']) for m in row['members']] != [int(s['doll_id']) for s in occupied]:
            return {}
        if any('position' in m and int(m['position']) != int(s['slot_position']) for m, s in zip(row['members'], occupied)):
            return {}
        result[row['id']] = {**group, 'bundle_sha256': session.get('bundle_sha256'), 'reference_data': session.get('reference_data')}
    return result


def remolding_uids(slot):
    """Reject incomplete core-slot references instead of partially applying them."""
    if slot.get('core_slots_present') != '1':
        raise ValueError('저장 제대의 리몰딩 슬롯이 미수집 상태입니다.')
    refs = [r for r in slot['equipment'] if r['reference_kind'] == 'remolding']
    if len(refs) != 6 or any(r['reference_status'] not in ('verified', 'empty') for r in refs):
        raise ValueError('저장 제대의 리몰딩 참조를 확인할 수 없습니다.')
    return [str(r['uid']) for r in refs if r['reference_status'] == 'verified']


_STATUS = {'verified':'확인', 'empty':'빈 슬롯', 'not_observed':'미수집', 'unavailable':'미수집', 'unmatched':'미확인'}
_CONDITIONS = {'default':'기본', 'basic_stats':'기본 능력치', 'character_element':'인형 속성', 'status':'상태', 'weakness':'약점', 'position':'위치'}
_PRIORITIES = {'default':'기본', 'lowest_hp':'체력 최저', 'highest_hp':'체력 최고', 'turbid_element':'탁류 속성', 'physical_element':'물리 속성', 'has_buff':'버프 보유', 'no_debuff':'디버프 없음', 'turbid_weakness':'탁류 약점', 'burn_weakness':'연소 약점', 'nearest':'가장 가까움', 'farthest':'가장 멂'}


def detail_rows(group, doll_names, names=None):
    """Plain-text rows for a saved snapshot; candidate labels are never turn actions."""
    names = names or {}
    def model(kind, value):
        if not value:
            return '미확인'
        return names.get(kind, {}).get(str(value)) or f'ID {value}'
    def ref(status, value, kind, model_id=None):
        if status == 'verified':
            return model(kind, model_id or value) + (f' · UID {value}' if model_id else '')
        return _STATUS.get(status, '미확인')
    sections = {}
    for slot in group['slots']:
        pos = int(slot['slot_position'])
        did = int(slot['doll_id'] or 0)
        label = f'{pos} · {doll_names.get(did, did) if did else "빈 슬롯"}'
        out = sections[label] = []
        if not did:
            out.append(('인형', '빈 슬롯'))
            continue
        out.append(('무기', ref(slot['weapon_reference_status'], slot['weapon_uid'], 'weapons', slot.get('weapon_model_id'))))
        out.append(('코어', (f"Lv.{slot['core_level'] or '미확인'} · {slot['core_model_id'] or '미확인'}" if slot['core_present']=='1' else '미수집')))
        for field, title in (('attachment_ref_count','부착물'), ('common_key_ref_count','공용키'), ('bond_key_ref_count','결약키'), ('fixed_key_count','고유키'), ('expansion_key_count','도약키')):
            if field in slot and slot[field] in ('', '0'):
                out.append((title, '미수집' if slot[field]=='' else '0개'))
        if slot.get('core_slots_present') == '0':
            out.append(('리몰딩 슬롯', '미수집'))
        for item in slot['equipment']:
            kind = item['reference_kind']
            title = {'attachment':'부착물', 'common_key':'결약키' if item['key_role']=='bond_key' else '공용키', 'remolding':'리몰딩'}.get(kind,kind)
            name_kind = {'attachment':'attachments', 'common_key':'common_keys', 'remolding':'remoldings'}.get(kind,kind)
            out.append((f"{title} {item['reference_position']}", ref(item['reference_status'], item['uid'], name_kind, item.get('key_model_id') or item.get('observed_model_id'))))
        for item in slot['keys']:
            kind = item['key_kind']
            title = '고유키' if kind == 'fixed_key' else '도약키'
            out.append((f"{title} {item['key_position']}", ref(item['reference_status'], item['key_id'], 'fixed_keys' if kind=='fixed_key' else 'expansion_keys')))
        movement = {'attack_controlled':'공격형', 'defense_controlled':'방어형', 'balance_controlled':'밸런스형'}.get(slot['movement_directive_status'])
        out.append(('이동 지침', f'{movement} (후보)' if movement else '미수집' if slot['skill_setting_present']=='0' else '미확인'))
        mode = slot.get('skill_mode_code')
        if mode:
            out.append(('전술 모드 코드', str(mode)))
            from gf2_account_import.skill_strategy_order import conditional_directive_status
            directive = conditional_directive_status(int(mode))
            out.append(('조건부 지침', '시간 순서 (후보)' if directive=='time_sequence_observed' else '미확인'))
        if not slot['variants']:
            out.append(('스킬 설정', '미수집' if slot['skill_setting_present']=='0' else '등록된 설정 없음'))
        for variant in slot['variants']:
            active = {'1':'활성', '0':'비활성'}.get(variant['active'], '미확인')
            out.append((f"스킬 설정 {variant['variant_position']}", f"{active} · 코드 {variant['submode_code'] or '미확인'}"))
            for skill in slot['skills']:
                if skill['variant_position'] != variant['variant_position']:
                    continue
                condition = _CONDITIONS.get(skill['condition_type_label'], '미확인')
                priority = _PRIORITIES.get(skill['priority_label'], '미확인')
                once = {'1':'예', '0':'아니오'}.get(skill['once_only_candidate'], '미확인')
                text = f"{ref(skill['reference_status'], skill['skill_id'], 'skills')} · {condition} / {priority} · 1회 {once} (후보)"
                if skill['parameter_code']:
                    text += f" · 코드 {skill['parameter_code']}"
                out.append((f"발동 순서 {skill['skill_position']}", text))
    return sections
