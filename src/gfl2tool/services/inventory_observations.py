"""Presentation of validated V35 observations; never feed candidates to optimizers."""
from __future__ import annotations
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from gf2_account_import.panel_equipment import observed_affix_display
from .panel_calculation import display_number

UNKNOWN = '미확인'
ABSENT = '미수집'
AFFIX_NAMES = {1:'공격력', 2:'체력', 4:'방어력', 9:'치명타', 10:'치명타 피해',
               29:'공격 보너스', 30:'체력 보너스', 33:'방어 보너스'}


def observed(value, *, missing=UNKNOWN):
    return missing if value is None or value == '' else str(value)


def candidate(value, suffix=''):
    return UNKNOWN if value is None or value == '' else f'{value}{suffix} (후보)'


def _decimal(value, divisor=1):
    if value is None or value == '':
        return None
    try:
        result = Decimal(str(value)) / divisor
        if not result.is_finite() or result < 0:
            return None
        return format(result.normalize(), 'f')
    except (InvalidOperation, ValueError, OverflowError):
        return None


def affix_display(row, *, developer=True, parent=None):
    """Display verified rounded values for consistent normalized options."""
    try:
        code = int(row.get('stat_code', ''))
    except (ValueError, TypeError):
        code = None
    name = AFFIX_NAMES.get(code, f'옵션 {observed(code)}' if developer else '이름 없는 옵션')
    unit = {'flat':'', 'percentage_points':'%'}.get(row.get('stat_unit_candidate'))
    base = _decimal(row.get('base_stat_milli_candidate'), 1000) if unit is not None else None
    final = _decimal(row.get('amplified_stat_milli_candidate'), 1000) if unit is not None else None
    calibration = _decimal(row.get('amplification_percent_candidate'))
    verified = observed_affix_display(row, parent)
    if verified is not None:
        base_v, percent, final_v = verified
        base_text = display_number(base_v) + unit
        final_text = UNKNOWN if final_v is None else display_number(final_v) + unit
        calibration_text = UNKNOWN if percent is None else f'{percent}%'
        summary = f'{name} {final_text}' if final_v is not None else f'{name} 기본 {base_text}'
        return {'name': name, 'base': base_text, 'calibration': calibration_text,
                'final': final_text, 'summary': summary}
    return {'name': name, 'base':candidate(base, unit or ''), 'calibration':candidate(calibration, '%'),
            'final':candidate(final, unit or ''), 'summary':f'{name} {candidate(final, unit or "")}' if final is not None else f'{name} 기본 {candidate(base, unit or "")}'}


def attachment_display(row, *, developer=True):
    options = [affix_display(a, developer=developer, parent=row) for a in (row.get('normalized_affixes') or []) if isinstance(a,dict)]
    # V35 field 4 can represent a set selection, not a verified enhancement level.
    return {'level':UNKNOWN, 'options':' · '.join(a['summary'] for a in options) or UNKNOWN,
            'calibration':' / '.join(a['calibration'] for a in options) or UNKNOWN,
            'detail':'\n'.join(f"{a['name']}: 기본 {a['base']} / 보정 {a['calibration']} / 보정 후 {a['final']}" for a in options)}


def common_key_evolution(row, *, developer=True):
    status = row.get('evolution_observation_status')
    if status == 'field_absent':
        return ABSENT
    if status == 'explicit_zero':
        return '0 관측 · 의미 미확인'
    if status != 'structure_candidate':
        return UNKNOWN
    options = []
    for position in range(1, 4):
        code = row.get(f'evolution_stat_code_{position}')
        stage = row.get(f'evolution_stage_candidate_{position}')
        if code in (None, '') or stage in (None, ''):
            continue
        label = {'9':'치명타','10':'치명타 피해','29':'공격 보너스'}.get(str(code), f'옵션 {code}' if developer else '이름 없는 옵션')
        options.append(f'{label} {candidate(stage, "단계")}')
    return ' · '.join(options) or UNKNOWN


def weapon_rank(row):
    if 'rank_reference_status' in row and row.get('rank_reference_status') != 'within_observed_positive_range':
        return UNKNOWN
    return observed(row.get('rank'))


def weapon_owner(row, reverse_owner=0):
    # A missing or contradictory modern owner must not be invented by the legacy projection.
    if 'owner_reference_status' in row:
        status = row.get('owner_reference_status')
        if status == 'verified':
            return int(row.get('equipped_doll_id') or 0), ''
        if status == 'owner_outside_owned_dolls':
            return 0, '보유 목록 외 참조'
        if status == 'no_link_observed':
            return 0, '장착 연결 미관측'
        return 0, UNKNOWN
    return int(row.get('equipped_doll_id') or reverse_owner or 0), ''


class AccountInventoryObservations:
    """Index one validated session by ID. Not a live game state or calculation."""
    def __init__(self, session):
        self.session = session
        self.rows = session['rows']
        self.by_id = {name: {str(r[key]):r for r in self.rows.get(name, [])} for name,key in (
            ('dolls.csv','doll_id'), ('doll_progress.csv','doll_id'), ('weapons.csv','uid'),
            ('attachments.csv','uid'), ('common_keys.csv','uid'))}
        self.groups = {}
        for name,key in (('doll_helix.csv','doll_id'),('doll_key_values.csv','doll_id'),
                         ('doll_core_slots.csv','doll_id'),('doll_skills.csv','doll_id'),
                         ('weapon_slot_observations.csv','weapon_uid'),('attachment_affixes.csv','uid')):
            index = defaultdict(list)
            for row in self.rows.get(name, []):
                index[str(row[key])].append(row)
            self.groups[name] = index

    def doll(self, doll_id, *, name_for=None, developer=True):
        did = str(doll_id)
        d = self.by_id['dolls.csv'].get(did)
        if d is None:
            return None  # linked/promoted form is not necessarily independently observed
        p = self.by_id['doll_progress.csv'].get(did, {})
        name_for = name_for or (lambda kind, model: f'ID {model}')
        def model(kind, value):
            return name_for(kind, int(value)) if value not in (None,'',0,'0') else UNKNOWN
        def yes(field, value, suffix=''):
            return observed(value) + suffix if p.get(field) == '1' and value not in (None,'') else ABSENT if p.get(field) != '1' else UNKNOWN
        def group(name, key):
            return self.groups[name].get(str(key), [])
        rank = observed(d.get('rank')) if d.get('rank_reference_status') == 'catalog_consistent' else UNKNOWN
        stage = observed(d.get('class_stage')) if d.get('class_stage_reference_status') == 'catalog_consistent' else UNKNOWN
        sections = {'성장': [('레벨',observed(d.get('level'))), ('돌파',rank),('승급',stage),
            ('결합도 Lv',yes('affinity_present',p.get('affinity_level'))),
            ('누적 결합도',yes('affinity_present',p.get('affinity_cumulative_xp'))),
            ('리몰딩 코어 Lv',yes('core_present',p.get('core_level'))), ('리몰딩 코어 ID',yes('core_present',p.get('core_model_id'))),
            ('아바타 ID',observed(p.get('costume_id')))]}
        helix = group('doll_helix.csv',did)
        sections['성장'].append(('뉴럴 헬릭스', ' / '.join(candidate(r.get('mask_set_bit_count_candidate')) for r in helix) if helix else ABSENT))
        if helix:
            sections['성장'].append(('헬릭스 노드 참조', ' / '.join(observed(r.get('static_node_count')) for r in helix)))
        panel = self.session.get('panel',{}).get('private_results',{})
        state = panel.get(int(did), panel.get(did,{})).get('affinity_gate_candidate',{}) or {}
        vowed = state.get('vowed_candidate')
        sections['성장'].append(('결약', ('예' if vowed else '아니오')+' (후보)' if type(vowed) is bool and state.get('status')!='conflict' else UNKNOWN))
        wuid = d.get('weapon_uid')
        w = self.by_id['weapons.csv'].get(str(wuid))
        eq = sections['장비'] = [('무기',model('weapons',w.get('item_id')) if w else UNKNOWN)]
        if w:
            eq.extend([('무기 Lv',observed(w.get('level'))), ('무기 돌파',weapon_rank(w)),
                       ('무기 스킨 ID',observed(w.get('weapon_skin_item_id')))])
            slots = group('weapon_slot_observations.csv',wuid)
            for s in sorted(slots,key=lambda r:int(r['wire_position'])):
                a = self.by_id['attachments.csv'].get(str(s.get('attachment_uid')))
                label = f"부착물 위치 {s['wire_position']}"
                if a is None:
                    eq.append((label, '빈 참조' if s.get('attachment_uid') == '0' else UNKNOWN))
                    continue
                a = {**a,'normalized_affixes':group('attachment_affixes.csv',a['uid'])}
                display = attachment_display(a, developer=developer)
                text = f"ID {a['part_id']} · {display['options']}" if developer else display['options']
                eq.append((label, text))
            if not slots:
                eq.append(('부착물 슬롯',ABSENT))
        keys = sections['키·스킬'] = []
        key_names = {'fixed_keys':'고유키','common_keys':'공용키','common_uids':'공용키 UID','expansion_keys':'도약키','bond_keys':'결약키','bond_uids':'결약키 UID'}
        for r in group('doll_key_values.csv',did):
            kind = r['kind']
            value = r.get('value')
            # Key kinds use the contract's exact strings; unknown kinds remain labelled, never remapped.
            display = observed(value)
            if kind in ('fixed_keys','common_keys','expansion_keys') and value not in (None,'',0,'0'):
                display = model(kind,value)
            elif value in (0,'0'):
                display = '0 (빈 참조)'
            if not developer and kind in ('bond_keys',) and value not in (None, '', 0, '0'):
                display = '이름 없음'
            keys.append((f"{key_names.get(kind,kind)} {r['position']}", display))
            if kind == 'common_uids' and value not in (None,'',0,'0'):
                key = self.by_id['common_keys.csv'].get(str(value))
                if key is not None:
                    keys.append((f"공용키 강화 {r['position']}", common_key_evolution(key, developer=developer)))
        if not keys:
            keys.append(('키 슬롯',ABSENT))
        for r in group('doll_core_slots.csv',did):
            uid = r.get('uid')
            value = observed(uid) if developer else ('빈 슬롯' if uid in (0, '0') else UNKNOWN if uid in (None, '') else '연결 있음')
            keys.append((f"코어 슬롯 {r['slot']}", value))
        for r in group('doll_skills.csv',did):
            keys.append((f"스킬 {r['position']}", f"ID {observed(r.get('skill_id'))} · {observed(r.get('condition_type_label'))} / {observed(r.get('priority_label'))}"))
        return sections
