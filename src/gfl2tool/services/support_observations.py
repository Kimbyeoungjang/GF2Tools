"""Read-only V35 support room view, bound to the backup's exact reference pack."""
from __future__ import annotations

import csv
import io
import hashlib
from collections import defaultdict
from pathlib import Path

from gf2_account_import.reference_data import baseline, load_index
from .account_reference_bridge import application_reference_cache, resolve_reference
from .account_v35 import read_saved_v35


# Descriptive Korean categories, not confirmed in-game effect names or formulas.
_SUPPORT_EFFECT_LABELS = {
    'hit_damage': '피해량 관련', 'element_add_physics': '실탄 피해 관련',
    'release_heal': '치유량 관련',
}
for _element, _name in {'fire':'작열', 'electric':'자력', 'ice':'빙점', 'poison':'강산', 'water':'격류'}.items():
    _SUPPORT_EFFECT_LABELS['mastery_' + _element] = _name + ' 속성 숙련 관련'
    _SUPPORT_EFFECT_LABELS['suppression_' + _element] = _name + ' 속성 제압 관련'


# Screen-transcribed descriptions for the exact grade/model only. The second
# level is an upgrade preview, not an observation of an upgraded account chip.
_SCREEN_REFERENCE_HASHES = frozenset({
    '77640aa4110039ad561ee6a2cafd53ee9eb6acc1aa17bbcea8a65ad560a7f40f',
    '9ade73e743e74185d8de9fa71124e2a30235b18060c4dde0d309630d4d0aa3f2',
})
_SCREEN_SPECIAL_MODEL = 2211506
_SCREEN_SPECIAL_STAGES = {
    1: (343, 106, 53000741, '5', '2', '10', '10', '5', '2.5', '150'),
    2: (344, 106, 53000742, '5.3', '2.2', '11', '11', '5.5', '2.7', '160'),
}

_SCREEN_LIGHT_MODEL = 2211401
_SCREEN_LIGHT_STAGES = {
    1: (217, 101, 53000131, '5', '5', '2.5', '75'),
    2: (218, 101, 53000132, '5.3', '6', '2.6', '80'),
}

_SCREEN_FIRE_MODEL = 2211503
_SCREEN_FIRE_STAGES = {
    2: (272, 103, 53000342, '5.3', '8', '11', '5.5', '2.7', '160'),
}

# Exact displayed skill descriptions: records sharing the same language ID
# and text can use the same transcription; changed templates are not extrapolated.
_SCREEN_COMBAT = {
    50006011: ('용융 프로토콜', '560148', 'ed9039e01c35cb29ca8cb7d4562d3e47e1654c1f153aa202530377efcbec66a6', ('멜트다운 지시',), None),
    50006021: ('용융 프로토콜', '560148', 'ed9039e01c35cb29ca8cb7d4562d3e47e1654c1f153aa202530377efcbec66a6', ('멜트다운 지시',), None),
    50006031: ('용융 프로토콜', '560148', 'ed9039e01c35cb29ca8cb7d4562d3e47e1654c1f153aa202530377efcbec66a6', ('멜트다운 지시',), None),
    50006041: ('용융 프로토콜', '560148', 'ed9039e01c35cb29ca8cb7d4562d3e47e1654c1f153aa202530377efcbec66a6', ('멜트다운 지시',), None),
    50006051: ('용융 프로토콜', '560148', 'ed9039e01c35cb29ca8cb7d4562d3e47e1654c1f153aa202530377efcbec66a6', ('멜트다운 지시',), None),
    50007013: ('전시안', '559992', '813179482dc256cec870d7a542d920345265e9a889961693ef49e73565c367d3', ('좌표 교정', '약점 표식'), ('750 + 정밀 수치 25%', '750 + 대열 강도 25%')),
    50007023: ('전시안', '559992', '813179482dc256cec870d7a542d920345265e9a889961693ef49e73565c367d3', ('좌표 교정', '약점 표식'), ('750 + 정밀 수치 25%', '750 + 대열 강도 25%')),
    50008081: ('키네틱 비트', '560269', '7732007edf80e431e9a5b681e6e44f08bb99cd149e7312bc0c7c91c8718c8645', ('쇄갑 선율',), ('925+90%</color> 전술 수치의', '925 + 대열 강도 90%</color>')),
    50008082: ('키네틱 비트', '560269', '7732007edf80e431e9a5b681e6e44f08bb99cd149e7312bc0c7c91c8718c8645', ('쇄갑 선율',), ('925+90%</color> 전술 수치의', '925 + 대열 강도 90%</color>')),
}


def special_effect_lines(effects, *, developer=False):
    """Avoid asserting an unknown numeric scale or condition in the normal UI."""
    if developer:
        return [f"{r['property_name']} · 인자 {r['arg3_raw']} / {r['arg4_raw']} / {r['arg5_raw']}" for r in effects]
    labels = dict.fromkeys(_SUPPORT_EFFECT_LABELS.get(r.get('property_name'), '기타 효과') for r in effects)
    return list(labels) + (['※ 효과 수치와 발동 조건은 확인이 필요합니다.'] if labels else [])


def reference_name(name, ident, *, developer=False, missing='이름 없음'):
    return name or (str(ident) if developer and ident not in (None, '') else missing)


def number(value):
    return None if value in (None, '') else int(value)


def _unique(rows, key):
    result = {}
    for row in rows:
        ident = key(row)
        if ident in result:
            raise ValueError('협동대열 참조 중복')
        result[ident] = row
    return result


def _group(rows, key):
    result = defaultdict(list)
    for row in rows:
        result[key(row)].append(row)
    return result


class SupportObservations:
    """Index a validated importer session; never merge latest API with old CSV."""

    @classmethod
    def from_repo(cls, repo):
        session = read_saved_v35(repo)
        if session is None:
            return None
        bundled = Path(__file__).resolve().parents[1] / 'reference_data' / 'approved_reference' / 'reference_data.json'
        index = resolve_reference(session['reference_data']['sha256'], application_reference_cache(repo.path.parent),
                                  bundled_index=bundled)
        return cls(session, baseline() if index is None else load_index(index))

    def __init__(self, session, snapshot):
        if session['reference_data'] != snapshot.metadata():
            raise ValueError('협동대열 참조 팩 불일치')
        self.rows = session['rows']
        self.snapshot = snapshot
        self.forms = _unique(self.rows.get('support_formations.csv', []), lambda r: int(r['position']))
        self.chips = _unique(self.rows.get('support_chips.csv', []), lambda r: (r['kind'], r['uid']))
        self.settings = next(iter(self.rows.get('support_settings.csv', [])), {})
        self.owned_units = self.rows.get('support_owned_units.csv')
        self.attributes = _group(self.rows.get('support_attributes.csv', []), lambda r: int(r['formation_position']))
        self.frames = _group(self.rows.get('support_frame_slots.csv', []), lambda r: int(r['formation_position']))
        self.specials = _group(self.rows.get('support_special_slots.csv', []), lambda r: int(r['formation_position']))
        self.units = _group(self.rows.get('support_units.csv', []), lambda r: int(r['formation_position']))
        self.ammo = _group(self.rows.get('support_unit_ammunition.csv', []), lambda r: (int(r['formation_position']), int(r['slot_position'])))
        self.stages = _unique(session.get('support_stages', {}).get('units', []), lambda r: (r['formation_position'], r['slot_position']))
        self.names = _unique(self._static('support_chip_models_ko.csv'), lambda r: (r['chip_kind'], int(r['model_id'])))
        self.texts = _unique(self._static('support_room_static_ko.csv'), lambda r: (r['reference_kind'], int(r['reference_id']), r['text_kind']))
        self.combat = _unique(self._static('support_combat_skills.csv'), lambda r: int(r['skill_id']))
        self.battle_links = _group(self._static('support_battle_skill_links.csv'), lambda r: int(r['record_id']))
        self.special_stages = _unique(self._static('support_special_stage_skills.csv'),
                                      lambda r: (int(r['model_id']), int(r['level'])))
        self.special_links = _group(self._static('support_skill_buff_links.csv'), lambda r: int(r['skill_id']))
        self.effects = _group(self._static('support_skill_effect_candidates.csv'), lambda r: int(r['effect_buff_id']))
        self.assignments = defaultdict(list)
        for kind, groups in (('normal', self.frames), ('special', self.specials)):
            for pos, rows in groups.items():
                for row in rows:
                    if row['uid']:
                        self.assignments[kind, row['uid']].append((pos, number(row.get('frame_id')), int(row['slot_position'])))
        self.reference = self._allocation_reference()

    def _static(self, filename):
        data = self.snapshot.data['static_tables/' + filename]
        return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))

    def _allocation_reference(self):
        slots = _unique(self._static('support_slot_capacity.csv'), lambda r: int(r['static_slot_id']))
        sizes = _unique(self._static('support_chip_size.csv'), lambda r: int(r['model_id']))
        primary = _unique(self._static('support_normal_chip_primary.csv'), lambda r: int(r['model_id']))
        if set(sizes) != set(primary):
            raise ValueError('소자 등급 참조 불일치')
        return {'support_slots': [{'id': int(r['static_slot_id']), 'frame_type': int(r['frame_id']),
                                  'slot_position': int(r['slot_position']), 'chip_tier': int(slots[int(r['static_slot_id'])]['size_code']),
                                  'capacity_cost': int(slots[int(r['static_slot_id'])]['capacity_candidate'])}
                                 for r in self._static('support_frame_slot_reference.csv')],
                'support_normal': [{'id': m, 'attribute_id': int(r['attribute_id']), 'chip_tier': int(sizes[m]['size_code'])}
                                   for m, r in primary.items()]}

    def text(self, kind, ident, text_kind='name'):
        return self.texts.get((kind, number(ident), text_kind), {}).get('text_ko') or ''

    def attr_name(self, attr, *, developer=True):
        return reference_name(self.text('support_attribute', attr), attr, developer=developer)

    def chip_name(self, kind, uid, *, developer=True):
        if not uid:
            return '빈 슬롯'
        row = self.chips.get((kind, uid))
        if row is None:
            return '미확인 참조'
        return reference_name(self.names.get((kind, int(row['model_id'])), {}).get('name_ko'), row['model_id'], developer=developer)

    def chip_rows(self, kind, *, developer=True):
        return [dict(r, name=self.chip_name(kind, uid, developer=developer), assignments=list(self.assignments[kind, uid]))
                for (k, uid), r in self.chips.items() if k == kind]

    def combat_screen_reference(self, skill):
        """Return display-only text for the exact observed template, not a damage formula."""
        if self.snapshot.metadata().get('sha256') not in _SCREEN_REFERENCE_HASHES:
            return None
        try:
            entry = _SCREEN_COMBAT.get(number(skill.get('skill_id')))
            if not entry:
                return None
            name, lang_id, digest, terms, correction = entry
            raw = skill.get('description_ko')
            if (skill.get('name_ko') != name or skill.get('description_lang_id') != lang_id
                    or not isinstance(raw, str) or hashlib.sha256(raw.encode()).hexdigest() != digest):
                return None
            for i, value in enumerate(terms):
                raw = raw.replace('{' + str(i) + '}', value)
            if correction:
                raw = raw.replace(*correction)
            return raw
        except (ValueError, TypeError):
            return None

    def unit_detail(self, row, *, developer=True):
        ident = number(row['unit_id'])
        skill = number(row['skill_id'])
        key = (int(row['formation_position']), int(row['slot_position']))
        # Static skill links can repeat across fields; deduplicate display only.
        linked = dict.fromkeys(int(r['battle_skill_id']) for r in self.battle_links.get(skill, [])
                               if developer or r.get('display_present') == '1')
        return {'name': reference_name(self.text('support_unit', ident), ident, developer=developer),
                'description': self.text('support_skill', skill, 'description'),
                'combat': [dict(self.combat.get(i, {'skill_id': str(i)}),
                                screen_description_ko=self.combat_screen_reference(self.combat.get(i, {}))) for i in linked],
                'ammunition': [reference_name(self.text('support_ammunition', r['ammunition_id']), r['ammunition_id'], developer=developer)
                               for r in self.ammo.get(key, [])], 'stage': self.stages.get(key)}

    def special_effect_detail(self, row):
        """Distinguish missing stage/link data from an explicitly empty effect list."""
        if row.get('amplification_reference_status') != 'catalog_consistent_explicit_stage':
            return {'status': 'unknown_stage', 'effects': []}
        try:
            stage = self.special_stages.get((number(row.get('model_id')), number(row.get('player_amplification_level'))))
            if not stage or any(number(row.get(account)) != number(stage[static]) for account, static in (
                ('amplification_break_record_id', 'break_record_id'),
                ('amplification_skill_group_id', 'skill_group_id'),
                ('amplification_skill_id', 'skill_id'),
            )):
                return {'status': 'stage_mismatch', 'effects': []}
        except (ValueError, TypeError, KeyError):
            return {'status': 'stage_mismatch', 'effects': []}
        links = self.special_links.get(int(stage['skill_id']), [])
        effects = []
        missing = not links
        for link in links:
            linked = self.effects.get(number(link.get('effect_buff_id')), []) if link.get('status') == 'catalog_linked' else []
            missing |= not bool(linked)
            effects.extend(dict(effect) for effect in linked)
        return {'status': ('partial_reference' if effects else 'missing_reference') if missing else 'linked_reference',
                'effects': effects}

    def special_screen_reference(self, row):
        """Display observed reference text without inferring the owned chip stage.

        A stage-2 preview is not proof of an actual upgrade or combat behavior.
        Unknown stages may show the explicitly labelled level-1 reference only.
        """
        if (self.snapshot.metadata().get('sha256') not in _SCREEN_REFERENCE_HASHES
                or row.get('kind') != 'special'):
            return None
        try:
            model = number(row.get('model_id'))
            configs = {_SCREEN_SPECIAL_MODEL: ('승격·영거리 접촉', _SCREEN_SPECIAL_STAGES),
                       _SCREEN_LIGHT_MODEL: ('승격·경량화 프로토콜', _SCREEN_LIGHT_STAGES),
                       _SCREEN_FIRE_MODEL: ('승격·화력 재구성', _SCREEN_FIRE_STAGES)}
            if model not in configs:
                return None
            name, stages = configs[model]
            if self.names.get(('special', model), {}).get('name_ko') != name:
                return None
            observed = number(row.get('player_amplification_level'))
            if observed is None:
                if row.get('amplification_reference_status') != 'field_absent' or any(
                        row.get(k) not in (None, '') for k in ('amplification_break_record_id',
                        'amplification_skill_group_id', 'amplification_skill_id')):
                    return None
                stage = 1
                basis = 'unobserved_stage_reference'
            else:
                stage = observed
                if self.special_effect_detail(row)['status'] != 'linked_reference':
                    return None
                basis = 'screen_observation' if stage == 1 or model == _SCREEN_FIRE_MODEL else 'upgrade_preview'
            if stage not in stages:
                return None
            rid, group, skill, *_ = stages[stage]
            ref = self.special_stages.get((model, stage), {})
            if tuple(number(ref.get(k)) for k in ('break_record_id','skill_group_id','skill_id')) != (rid, group, skill):
                return None
            # Even a stage-1 reference requires complete static effect linkage.
            candidate = dict(row, player_amplification_level=stage,
                             amplification_reference_status='catalog_consistent_explicit_stage',
                             amplification_break_record_id=rid, amplification_skill_group_id=group,
                             amplification_skill_id=skill)
            if self.special_effect_detail(candidate)['status'] != 'linked_reference':
                return None
        except (ValueError, TypeError, KeyError):
            return None
        if model == _SCREEN_FIRE_MODEL:
            _, _, _, damage, weakness, tile, physical, basic_bonus, mastery = stages[stage]
            return {'level': stage, 'basis': basis, 'lines': [
                f'공격·방어·체력 보너스 각각 +{basic_bonus}%', f'전속성 증폭 +{mastery}',
                f'화력 재구성 IV · Lv.{stage}', f'인형이 주는 피해 +{damage}%.',
                f'약점 공격 시 주는 피해 +{weakness}%.',
                f'연소, 빙결 및 그 파생계 타일 위에 있는 목표 공격 시 주는 피해 +{tile}%.',
                f'해당 목표가 어떠한 위상 타일 위에도 있지 않을 경우 주는 물리 피해 +{physical}%.',
            ]}
        if model == _SCREEN_LIGHT_MODEL:
            _, _, _, damage, tile, basic_bonus, mastery = stages[stage]
            return {'level': stage, 'basis': basis, 'lines': [
                f'공격·방어·체력 보너스 각각 +{basic_bonus}%', f'전속성 증폭 +{mastery}',
                f'경량화 프로토콜 III · Lv.{stage}', f'권총 인형이 주는 피해 +{damage}%.',
                f'임의의 위상 타일 위에 있을 시, 주는 피해 또는 치료 +{tile}%.',
            ]}
        _, _, _, damage, stack, cap, tile, physical, basic_bonus, mastery = stages[stage]
        return {'level': stage, 'basis': basis, 'lines': [
            f'공격·방어·체력 보너스 각각 +{basic_bonus}%',
            f'전속성 증폭 +{mastery}',
            f'영거리 접촉 IV · Lv.{stage}',
            f'인형이 주는 피해 +{damage}%.',
            f'아군 유닛이 피해를 1회 줄 때마다 다음 피해 +{stack}%, 최대 +{cap}%, 1턴간 지속.',
            f'연소, 탁류 및 그 파생계 타일 위에 있는 목표 공격 시 주는 피해 +{tile}%.',
            f'해당 목표가 어떠한 위상 타일 위에도 있지 않을 경우 주는 물리 피해 +{physical}%.',
        ]}

    def special_effects(self, row):
        return self.special_effect_detail(row)['effects']

    def allocation_document(self):
        """Use only observed occupied slots and verified chip models/attributes."""
        forms = []
        static_slots = {(r['frame_type'], r['slot_position']): r['id'] for r in self.reference['support_slots']}
        for pos, row in self.forms.items():
            frames = {}
            for frame, rows in _group(self.frames.get(pos, []), lambda r: int(r['frame_id'])).items():
                slots = _unique(rows, lambda r: int(r['slot_position']))
                if set(slots) != set(range(1, 8)) or any(number(r['static_slot_id']) != static_slots.get((frame,i)) for i,r in slots.items()):
                    raise ValueError('협동대열 슬롯 자료 불완전')
                frames[str(frame)] = {'frame_id': frame, 'slots': [slots[i]['uid'] or None for i in range(1, 8)]}
            forms.append({'position': pos, 'used_capacity': number(row['used_capacity']), 'frames': frames})
        normal = {uid: {'model_id': int(r['model_id']), 'attributes': [number(r[f'attr_{i}']) for i in range(1, 7)]}
                  for (kind, uid), r in self.chips.items() if kind == 'normal' and all(r.get(k) == 'catalog_consistent' for k in ('model_reference_status', 'primary_reference_status', 'secondary_count_reference_status', 'secondary_value_reference_status'))}
        return {'status': {k: 'observed' if f in self.rows else 'missing' for k, f in
                           (('support_formations', 'support_formations.csv'), ('support_chips', 'support_chips.csv'))},
                'sections': {'support_formations': {'formations': forms}, 'support_chips': {'normal': normal}}}

    def suggest(self, position, weights=(1, 1, 1, 1, 1, 1), *, full_layout=False):
        from .support_allocation import suggest_support_chips, suggest_support_layout
        document = self.allocation_document()
        if not full_layout:
            return suggest_support_chips(document, self.reference, formation_positions=[position], weights=weights)
        return suggest_support_layout(document, self.reference, position, self.capacity_limit(position), weights=weights)

    def capacity_limit(self, position):
        row = self.forms.get(position, {})
        level = number(self.settings.get('level'))
        levels = _unique(self._static('support_level_attribute_totals.csv'), lambda r: int(r['level']))
        limit = number(levels.get(level, {}).get('capacity_candidate'))
        if (self.settings.get('level_reference_status') != 'catalog_consistent'
                or row.get('capacity_comparison_status') not in ('matches_both', 'matches_occupied_slots')
                or limit != number(row.get('level_capacity_candidate'))):
            limit = None
        return limit


    def stage_options(self, position):
        """Only thresholds bound to a known unit and its matching reference."""
        return {slot: stage for (pos,slot),stage in self.stages.items()
                if pos == position and stage.get('status') == 'matches_observed'
                and stage.get('thresholds') and stage.get('observed_stage') is not None}

    def suggest_stages(self, position, targets, *, should_cancel=None, use_solver=True, isolate_solver=False):
        from .support_allocation import _failure, suggest_support_layout
        from .support_stage_allocation import suggest_support_stage_layout
        if should_cancel and should_cancel():
            raise InterruptedError('작업이 취소되었습니다.')
        options = self.stage_options(position)
        if (not isinstance(targets, dict) or not targets or any(type(k) is not int or k not in options
                or type(v) is not int for k,v in targets.items())):
            return _failure('invalid_targets', '검증된 지원 유닛의 목표 단계를 선택하세요.')
        required = [0]*6
        for slot, target in targets.items():
            stage = next((s for s in options[slot]['thresholds']['stages'] if s['stage']==target), None)
            if stage is None:
                return _failure('invalid_targets', '존재하지 않는 스킬 단계입니다.')
            for req in stage['requirements']:
                attr = req['attribute_id']-1
                required[attr] = max(required[attr], req['required'])
        attrs = _unique(self.attributes.get(position, []), lambda r: int(r['attribute_id']))
        if set(attrs) != set(range(1,7)) or any(r.get('attribute_sum_status') != 'catalog_consistent_candidate'
                                              for r in attrs.values()):
            return _failure('missing_attributes', '레벨 기준 및 현재 능력치 합을 확인할 수 없습니다.')
        base = [number(attrs[i]['level_base_candidate']) for i in range(1,7)]
        current = [number(attrs[i]['value']) for i in range(1,7)]
        chips = [number(attrs[i]['normal_chip_sum']) for i in range(1,7)]
        if any(type(x) is not int or x < 0 for x in base+current+chips) or current != [a+b for a,b in zip(base,chips)]:
            return _failure('missing_attributes', '현재 능력치와 일반 소자 합이 일치하지 않습니다.')
        document = self.allocation_document()
        limit = self.capacity_limit(position)
        checked = suggest_support_layout(document,self.reference,position,limit)
        if should_cancel and should_cancel():
            raise InterruptedError('작업이 취소되었습니다.')
        if checked['status'] != 'ok':
            return checked
        if checked['current_attributes'] != chips:
            return _failure('attribute_mismatch', '장착 소자와 관측 능력치 합이 일치하지 않습니다.')
        result = suggest_support_stage_layout(document,self.reference,position,limit,base=base,required=required,
                                              should_cancel=should_cancel,use_solver=use_solver,isolate_solver=isolate_solver)
        if result['status'] != 'ok':
            return result
        details = []
        for slot, stage in sorted(options.items()):
            stages = stage['thresholds']['stages']
            panel = result['suggested_panel']
            met = max((s['stage'] for s in stages if all(panel[r['attribute_id']-1]>=r['required']
                       for r in s['requirements'])), default=None)
            target = targets.get(slot)
            target_row = next((s for s in stages if s['stage']==target), None)
            target_met = None if target_row is None else all(panel[r['attribute_id']-1]>=r['required'] for r in target_row['requirements'])
            details.append({'slot':slot,'name':self.text('support_unit',stage['unit_id']) or str(stage['unit_id']),
                            'observed_stage':stage['observed_stage'],'target_stage':target,
                            'suggested_stage':met,'target_met':target_met})
        result['unit_stages'] = details
        return result
