"""Local, capture-bound formation loadouts. No mutation of inventory or original formations."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction

from gf2_account_import.account_semantics import set_catalog, set_selection
from gf2_account_import import weapon_property_catalog as wp, common_key_enhancement_catalog as ck
from gf2_account_import.panel_equipment import AFFIX_MAP, affix_panel_value, key_stage_scenarios, observed_key_overlay, observed_affix_display
from gf2_account_import.reference_data import load_index, use_snapshot
from .account_reference_bridge import reference_for_identity, application_reference_cache
from .loadout_reference import bundled_compatibility, resolve_compatibility
from .account_v35 import read_saved_v35
from .formation_preferences import FormationMemberPreferenceStore
from .formations import FormationService
from .key_allocation import key_owner_compatible
from .data_operation_guard import exclusive_data_operation

_UNSPECIFIED_ENTRY = object()

FIELDS = (2, 5, 3, 29, 32, 30, 9, 10)
FIELD_LABELS = dict(zip(FIELDS, ('공격력', '방어력', '체력', '공격 보너스', '방어 보너스', '체력 보너스', '치명타', '치명타 피해')))


def compatibility():
    return bundled_compatibility()


def _uid(value):
    return str(value) if value not in (None, '', '0', 0) else ''


def _indexed(rows, name, key='uid'):
    return {str(r[key]): r for r in rows.get(name, [])}


def _group(rows, name, key):
    out = defaultdict(list)
    for r in rows.get(name, []):
        out[str(r[key])].append(r)
    return out


def _reference_value(row):
    if row.get('reference_status') == 'verified':
        return _uid(row['uid']) or None
    return '' if row.get('reference_status') == 'empty' else None


class FormationLoadouts:
    @classmethod
    def from_repo(cls, repo, plan_id):
        service = FormationService(repo)
        with repo.read_transaction():
            session = read_saved_v35(repo)
            if session is None:
                raise ValueError('최신 계정 백업을 다시 가져오세요.')
            plan = service.get(plan_id)
            source = service.captured_formation(plan_id)
        idx = reference_for_identity(session['reference_data']['sha256'], repo.path.parent)
        if idx is None:
            raise ValueError('최신 호환 참조 팩이 필요합니다.')
        snapshot = load_index(idx)
        return cls(session, snapshot, plan, source, catalog=resolve_compatibility(snapshot, application_reference_cache(repo.path.parent)))

    def __init__(self, session, snapshot, plan, source=None, catalog=None):
        self.catalog = compatibility() if catalog is None else catalog
        self.digest = session['bundle_sha256']
        self.identity = session['reference_data']['sha256']
        if self.catalog.get('schema') != 1 or self.identity != snapshot.sha256 or self.identity != self.catalog['reference_sha256']:
            raise ValueError('장비 호환성 참조 버전이 일치하지 않습니다.')
        self.snapshot, self.plan, self.source = snapshot, plan, source
        rows = session['rows']
        self.dolls = _indexed(rows, 'dolls.csv', 'doll_id')
        self.progress = _indexed(rows, 'doll_progress.csv', 'doll_id')
        self.weapons = _indexed(rows, 'weapons.csv')
        self.parts = _indexed(rows, 'attachments.csv')
        self.keys = _indexed(rows, 'common_keys.csv')
        self.affixes = _group(rows, 'attachment_affixes.csv', 'uid')
        self.weapon_slots = _group(rows, 'weapon_slot_observations.csv', 'weapon_uid')
        self.panel_slot_evidence = session.get('panel', {}).get('private_results', {})
        self.key_slots = _group(rows, 'doll_key_values.csv', 'doll_id')
        self.key_owners = {r['uid']: r for r in rows.get('equipment_owner_links.csv', [])
                           if r['kind'] == 'common_key'}
        # A complete validated session may omit the owner field for a detached
        # key. Do not extend that rule to synthetic/legacy or incomplete graphs.
        from .panel_calculation import VALIDATED_PANEL_REFERENCE
        self.complete_key_owners = (session.get('schema') == 'gf2-account-import-session-1'
            and self.identity == VALIDATED_PANEL_REFERENCE
            and set(self.key_owners) == set(self.keys)
            and all(r.get('reference_status') in ('verified','slot_only','detached') for r in self.key_owners.values()))
        self.key_claims = Counter(r['value'] for r in rows.get('doll_key_values.csv', [])
                                  if r['kind'] in ('common_uids', 'bond_uids') and _uid(r['value']))
        self.members = {str(m['position']): str(m['doll_id']) for m in plan['members']}
        if any(d not in self.catalog['dolls'] for d in self.members.values()):
            raise ValueError('인형 장비 관측값이 없습니다.')

    def slots(self, did):
        weapon_type = self.catalog['dolls'][str(did)]
        return {str(v[1]): v[2] for v in self.catalog['types'].values() if v[0] == weapon_type}

    def part_slot(self, uid):
        row = self.parts.get(uid, {})
        model = self.catalog['parts'].get(str(row.get('part_id')))
        return self.catalog['types'].get(str(model[0])) if model else None

    def choices(self, did, kind, slot=None):
        weapon_type = self.catalog['dolls'][str(did)]
        if kind == 'weapon':
            return [uid for uid,r in self.weapons.items() if self.catalog['weapons'].get(str(r['item_id']), [None])[0] == weapon_type]
        if kind == 'parts':
            return [uid for uid in self.parts if (t := self.part_slot(uid)) and t[0] == weapon_type and str(t[1]) == str(slot)]
        if kind == 'keys':
            return [uid for uid,r in self.keys.items() if r['key_type'] == '2']
        raise ValueError('지원하지 않는 장비 유형')

    def _compatible_uid(self, did, kind, slot, uid):
        weapon_type = self.catalog['dolls'][str(did)]
        if kind == 'weapon':
            row = self.weapons.get(uid)
            return row is not None and self.catalog['weapons'].get(str(row['item_id']), [None])[0] == weapon_type
        if kind == 'parts':
            typ = self.part_slot(uid) if uid in self.parts else None
            return bool(typ and typ[0] == weapon_type and str(typ[1]) == str(slot))
        if kind == 'keys':
            row = self.keys.get(uid)
            return row is not None and row['key_type'] == '2'
        raise ValueError('지원하지 않는 장비 유형')

    def label(self, kind, uid):
        if uid is None:
            return '미수집'
        if uid == '':
            return '빈 슬롯'
        if kind == 'weapon':
            r = self.weapons[uid]
            name = self.catalog['weapons'].get(str(r['item_id']), [None, ''])[1] or r['item_id']
            return f"{name} · Lv.{r['level']} · #{uid}"
        if kind == 'parts':
            r = self.parts[uid]
            name = self.catalog['parts'].get(str(r['part_id']), [None, ''])[1] or r['part_id']
            return f'{name} · #{uid}'
        r = self.keys[uid]
        return f"{self.catalog['key_names'].get(str(r['key_id'])) or r['key_id']} · #{uid}"

    def _parts_from_refs(self, did, refs, complete):
        # A missing UID is not an explicit empty slot. Preserve positive
        # model/slot joins, but do not assign a missing observation to a slot.
        result = dict.fromkeys(self.slots(did), '' if complete and None not in refs else None)
        for uid in refs:
            if uid in (None, ''):
                continue
            typ = self.part_slot(uid)
            if not typ or typ[0] != self.catalog['dolls'][did] or str(typ[1]) not in result:
                return dict.fromkeys(result)
            slot = str(typ[1])
            if result[slot] not in (None, ''):
                return dict.fromkeys(result)
            result[slot] = uid
        return result

    def observed_empty_key_slots(self, did):
        """Paired, complete zero model/UID slots; not proof of slot unlock.

        Keep these separate from ``current()``'s protected placeholders. Only
        explicit planning mode may propose a key for one of these positions.
        """
        did = str(did)
        prog = self.progress.get(did, {})
        if not self.complete_key_owners or any(prog.get(k) != '1' for k in ('common_keys_present', 'common_uids_present')):
            return frozenset()
        vectors = {}
        for kind in ('common_keys', 'common_uids'):
            rows = [r for r in self.key_slots.get(did, []) if r['kind'] == kind]
            if sorted(r['position'] for r in rows) != ['1', '2', '3']:
                return frozenset()
            vectors[kind] = {int(r['position'])-1: _uid(r['value']) for r in rows}
        empty = set()
        for i, uid in vectors['common_uids'].items():
            model = vectors['common_keys'][i]
            if not uid and not model:
                empty.add(i)
            elif not uid or not model or str(self.keys.get(uid, {}).get('key_id')) != model:
                return frozenset()
        return frozenset(empty)

    def current(self):
        out = {}
        for pos,did in self.members.items():
            w = _uid(self.dolls.get(did, {}).get('weapon_uid')) or None
            weapon = self.weapons.get(w, {})
            if weapon.get('owner_reference_status') != 'verified' or weapon.get('equipped_doll_id') != did:
                w = None
            refs = self.weapon_slots.get(w, [])
            # A validated V36 ownership inventory may prove no equipped parts
            # without reconstructing the original wire vector.
            context = (getattr(self, 'panel_slot_evidence', {}).get(int(did) if str(did).isdecimal() else did, {}).get('weapon_slot_context') or {})
            empty = bool(w and len(refs)==4 and (
                         (context.get('single_empty_corroborated')
                          and sum(r['attachment_uid'] in ('', None) for r in refs)==1
                          and sum(bool(_uid(r['attachment_uid'])) for r in refs)==3)
                         or (context.get('all_empty_v36_corroborated')
                             and all(r['attachment_uid'] in ('', None) for r in refs))))
            parts = self._parts_from_refs(did, [None if r['attachment_uid'] in ('', None) and not empty else _uid(r['attachment_uid']) for r in refs],
                                          sorted(int(r['wire_position']) for r in refs) == list(range(1, len(self.slots(did))+1)))
            if w and not refs and context.get('no_rows_v36_inventory_empty') and len(self.slots(did)) == 4:
                parts = dict.fromkeys(self.slots(did), '')
            keys = [None]*3
            for r in self.key_slots[did]:
                if r['kind'] == 'common_uids' and 1 <= int(r['position']) <= 3:
                    uid = _uid(r['value']) if r['value'] not in ('', None) else None
                    if uid and (not self._compatible_uid(did, 'keys', None, uid)
                                or self.key_claims[uid] != 1
                                or not key_owner_compatible({'owner_link': self.key_owners.get(uid)}, did)):
                        uid = None
                    keys[int(r['position'])-1] = uid
            out[pos] = {'weapon': w, 'parts': parts, 'keys': keys}
        return out

    def captured(self):
        if not self.source or self.source.get('bundle_sha256') != self.digest:
            raise ValueError('현재 계정 백업과 일치하는 저장 제대 원본이 없습니다.')
        by_pos = {str(s['slot_position']): s for s in self.source['slots']}
        out = {}
        for pos,did in self.members.items():
            s = by_pos.get(pos)
            if not s or s.get('doll_id') != did:
                raise ValueError('저장 제대의 인형 배치가 변경되었습니다.')
            w = _reference_value({'reference_status':s['weapon_reference_status'],'uid':s['weapon_uid']})
            refs = [r for r in s['equipment'] if r['reference_kind']=='attachment']
            parts = self._parts_from_refs(did, [_reference_value(r) for r in refs], len(refs)==len(self.slots(did)))
            keys = [None]*3
            for r in s['equipment']:
                if r['reference_kind']=='common_key' and r['key_role']=='common_key' and 1<=int(r['reference_position'])<=3:
                    keys[int(r['reference_position'])-1] = _reference_value(r)
            out[pos] = {'weapon':w,'parts':parts,'keys':keys}
        return out

    def available_sources(self, store):
        """Validate each baseline independently; a stale saved plan must not block current gear."""
        valid = []
        unavailable = {}
        readers = [('current', self.current), ('captured', self.captured),
                   ('saved', lambda: self.read(store))]
        for name, reader in readers:
            try:
                draft = reader()
                if draft is None:
                    unavailable[name] = '현재 계정과 일치하는 장비 계획이 없습니다.'
                    continue
                clean = self.validate(draft)
                if not clean:
                    unavailable[name] = '제대에 인형을 먼저 배치하세요.'
                    continue
                valid.append(name)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                unavailable[name] = str(exc)
        return valid, unavailable

    def validate(self, loadouts):
        if not isinstance(loadouts, dict) or set(loadouts) != set(self.members):
            raise ValueError('제대 인형 구성이 변경되었습니다.')
        used = {k:set() for k in ('weapon','parts','keys')}
        for pos,did in self.members.items():
            row = loadouts[pos]
            if not isinstance(row,dict) or set(row)!={'weapon','parts','keys'} or not isinstance(row['parts'],dict) or set(row['parts'])!=set(self.slots(did)) or not isinstance(row['keys'],list) or len(row['keys'])!=3:
                raise ValueError('장비 슬롯 구조 불일치')
            if not row['weapon'] and any(row['parts'].values()):
                raise ValueError('무기 없이 부착물을 배치할 수 없습니다.')
            for kind, slot, uid in [('weapon',None,row['weapon']), *[('parts',s,u) for s,u in row['parts'].items()], *[('keys',None,u) for u in row['keys']]]:
                if uid is None or uid == '':
                    continue
                if not isinstance(uid,str) or not self._compatible_uid(did,kind,slot,uid):
                    raise ValueError('보유하지 않거나 호환되지 않는 장비입니다.')
                if uid in used[kind]:
                    raise ValueError('같은 장비를 제대 내 중복 배치할 수 없습니다.')
                used[kind].add(uid)
        return deepcopy(loadouts)

    def _binding(self):
        return {'created_at':self.plan['created_at'],'bundle_sha256':self.digest,'reference_sha256':self.identity,'members':self.members}

    def saved_entry(self, store):
        """Snapshot only this plan, not unrelated presets or skill cycles."""
        return deepcopy(store.load(strict=True).get('equipment_plans', {}).get(str(self.plan['id'])))

    def read_entry(self, entry):
        if not isinstance(entry,dict) or entry.get('binding') != self._binding():
            return None
        return self.validate(entry['loadouts'])

    def read(self, store):
        return self.read_entry(store.load().get('equipment_plans', {}).get(str(self.plan['id'])))

    @exclusive_data_operation('repo', attribute='path', parent=True)
    def save(self, repo, loadouts, *, expected_entry=_UNSPECIFIED_ENTRY):
        # Reserve the DB while checking identity and writing the local sidecar.
        # The process guard also excludes backup/restore/integrated apply.
        from .data_backup import pending_restore_info
        if pending_restore_info(repo.path.parent):
            raise ValueError('전체 백업 복원을 완료한 후 저장하세요.')
        with repo.transaction(immediate=True):
            fresh = type(self).from_repo(repo,self.plan['id'])
            if fresh._binding() != self._binding():
                raise ValueError('계정 또는 제대 구성이 변경되었습니다.')
            clean = fresh.validate(loadouts)
            store = FormationMemberPreferenceStore(repo.path.parent)
            payload = store.load(strict=True)
            entries = payload.setdefault('equipment_plans', {})
            key = str(self.plan['id'])
            if expected_entry is not _UNSPECIFIED_ENTRY and entries.get(key) != expected_entry:
                raise ValueError('다른 곳에서 장비 계획이 변경되었습니다. 창을 다시 열어 주세요.')
            entries[key] = {'binding':fresh._binding(),'loadouts':clean}
            store.save(payload)

    def set_effects(self):
        with use_snapshot(self.snapshot):
            return set_catalog()[1]

    def part_set(self, uid):
        if uid is None:
            return None, 'unobserved'
        if not uid:
            return None, 'empty'
        r = self.parts[uid]
        # Approved compatibility slot 2 is the firearm muzzle; it never
        # participates in the three-piece combat set, but its affixes count.
        slot = self.part_slot(uid)
        if slot is not None and slot[1] == 2:
            return None, 'no_static_set_plan'
        with use_snapshot(self.snapshot):
            models, _ = set_catalog()
            status = r.get('upgrade_reference_status')
            raw = r.get('upgrade_level_candidate')
            if status == 'catalog_consistent_candidate' and raw and str(raw).isdecimal():
                return set_selection(int(r['part_id']), int(raw), models)
            if status == 'field_absent' and not raw:
                return set_selection(int(r['part_id']), None, models)
        return None, 'unconfirmed'

    def set_summary(self, row):
        counts = Counter()
        unknown = 0
        for uid in row['parts'].values():
            effect, status = self.part_set(uid)
            if effect is not None:
                counts[effect] += 1
            elif status not in ('empty', 'no_static_set_plan'):
                unknown += 1
        effects = self.set_effects()
        return [(e, n, effects[e][0], effects[e][2]) for e, n in sorted(counts.items())], unknown

    def combat_weapon_skill(self, uid):
        """Static stage reference; None means unavailable, not zero."""
        row = self.weapons.get(uid, {})
        if row.get('rank_reference_status') != 'within_observed_positive_range':
            return None
        try:
            with use_snapshot(self.snapshot):
                ref = wp.break_reference(int(row['item_id']), int(row['rank']))
            return ref.skill_id if ref else None
        except (KeyError, TypeError, ValueError):
            return None

    def combat_effect_selection(self, row):
        """Use the revision-bound rule subset only for verified active equipment."""
        from .combat_effect_rules import REFERENCE_SHA256, required_effect_state_fields
        if self.identity != REFERENCE_SHA256:
            return {'reason':'전투 효과 참조 버전 불일치'}
        weapon = self.combat_weapon_skill(row['weapon'])
        if weapon is None:
            return {'reason':'무기 스킬 확인 필요'}
        rows, unknown = self.set_summary(row)
        if unknown:
            return {'reason':'세트 충족 여부 확인 필요'}
        active = [e for e,n,need,_ in rows if n >= need]
        if len(active) > 1:
            return {'reason':'복수 세트 효과 미지원'}
        sid = self.set_effects()[active[0]][1] if active else 0
        try:
            required_effect_state_fields(weapon,sid)
        except ValueError:
            return {'reason':'아직 해석하지 않은 무기 또는 세트 효과'}
        return {'weapon_skill_id':weapon,'set_skill_id':sid}

    def combat_effect_changes(self, before, after):
        """Reference-level change warnings, never a damage coefficient."""
        notices = []
        if before['weapon'] != after['weapon']:
            a, b = (self.combat_weapon_skill(r['weapon']) for r in (before, after))
            if a is None or b is None:
                notices.append('무기 스킬 확인 필요')
            elif a != b:
                notices.append('무기 스킬 변경')
        old, new = (self.set_summary(r) for r in (before, after))
        def active(rows):
            return {e:name for e,n,need,name in rows if n >= need}
        a, b = active(old[0]), active(new[0])
        if a.keys() - b.keys():
            notices.append('기존 세트 해제: ' + ', '.join(a[e] for e in sorted(a.keys()-b.keys())))
        if b.keys() - a.keys():
            notices.append('신규 세트 충족: ' + ', '.join(b[e] for e in sorted(b.keys()-a.keys())))
        if old[1] or new[1]:
            notices.append('세트 충족 여부 일부 미확인')
        return notices

    def part_contributions(self, uid, *, hypotheses=False):
        """Single attachment candidate; missing data is never scored as zero."""
        if uid is None:
            return dict.fromkeys(FIELDS)
        result = dict.fromkeys(FIELDS, Fraction(0))
        if uid == '':
            return result
        r = self.parts[uid]
        opts = self.affixes[uid]
        if r['affix_reference_status'] not in ('catalog_consistent', 'explicit_zero') or r['affix_count'] != str(len(opts)):
            return dict.fromkeys(FIELDS)
        for opt in opts:
            mapping = AFFIX_MAP.get(int(opt['stat_code']))
            if not mapping or mapping[1] != opt['stat_unit_candidate']:
                return dict.fromkeys(FIELDS)
            f, unit, _ = mapping
            value = opt['amplified_stat_milli_candidate']
            if not value:
                display = observed_affix_display(opt, r)
                if display is not None and display[1] == 0 and display[2] is not None:
                    value = opt['base_stat_milli_candidate']
            if not value and hypotheses and r['calibration_status'] == 'field_absent' and r['calibration_observation_source'] == 'absent':
                value = opt['base_stat_milli_candidate']
            if not value:
                result[f] = None
            elif result[f] is not None:
                result[f] += affix_panel_value(int(value), unit, round_each=True)
        return result

    def key_contributions(self, uid, *, hypotheses=False):
        """Single common-key contribution in the same units as the comparison UI."""
        if uid is None:
            return dict.fromkeys(FIELDS)
        if uid == '':
            return dict.fromkeys(FIELDS, Fraction(0))
        r = self.keys[uid]
        if r['key_type'] != '2':
            return dict.fromkeys(FIELDS)
        with use_snapshot(self.snapshot):
            refs = ck.base_properties(int(r['key_id']))
            if refs is None:
                return dict.fromkeys(FIELDS)
            raw = {p.field_code:p.value_units for p in refs}
            status = r['evolution_observation_status']
            uncertain = set()
            if status == 'structure_candidate':
                scenario = key_stage_scenarios(r, linear=True)
                if scenario is None:
                    return dict.fromkeys(FIELDS)
                if hypotheses or observed_key_overlay(r, scenario):
                    raw = scenario['max_stage_overlay_candidate']
                else:
                    # Only these decoded option fields can change. Match the
                    # account panel's field-level uncertainty, not a blanket null.
                    uncertain = {AFFIX_MAP[int(r[f'evolution_stat_code_{i}'])][0]
                                 for i in range(1, int(r['evolution_option_count_candidate'])+1)}
            elif status not in ('field_absent', 'explicit_zero'):
                return dict.fromkeys(FIELDS)
        return {f: None if f in uncertain else Fraction(raw.get(f, 0), 10) for f in FIELDS}

    def contributions(self, row, *, hypotheses=False):
        """Eight equipment-only fields. Null is unknown; no set/combat/bond effects."""
        weapon = dict.fromkeys(FIELDS, Fraction(0))
        parts = dict.fromkeys(FIELDS, Fraction(0))
        keys = dict.fromkeys(FIELDS, Fraction(0))
        with use_snapshot(self.snapshot):
            uid = row['weapon']
            if uid is None:
                weapon = dict.fromkeys(FIELDS)
            elif uid:
                r = self.weapons[uid]
                props = wp.base_properties(int(r['item_id']))
                scale = wp.panel_level_reference(int(r['level'])) if r['level'].isdecimal() else None
                rank_ok = wp.direct_panel_rank_known(r)
                if props is None or scale is None or not rank_ok or r['level_reference_status']!='within_observed_positive_range':
                    weapon = dict.fromkeys(FIELDS)
                else:
                    raw = {p.field_code:p.value_units for p in props}
                    for i,f in enumerate((2,5,3)):
                        weapon[f] = Fraction(wp.panel_flat_value(raw.get(f,0),scale[i]))
                    for f in (29,32,30,9,10):
                        weapon[f] = Fraction(raw.get(f,0),10)
            for uid in row['parts'].values():
                values = self.part_contributions(uid, hypotheses=hypotheses)
                for f in FIELDS:
                    if parts[f] is None or values[f] is None:
                        parts[f] = None
                    else:
                        parts[f] += values[f]
            for uid in row['keys']:
                values = self.key_contributions(uid, hypotheses=hypotheses)
                for f in FIELDS:
                    if keys[f] is None or values[f] is None:
                        keys[f] = None
                    else:
                        keys[f] += values[f]
        return {'weapon':weapon,'parts':parts,'keys':keys}

    def compare(self, before, after, *, hypotheses=False):
        a,b = (self.contributions(r,hypotheses=hypotheses) for r in (before,after))
        result = {}
        for f in FIELDS:
            x,y = (sum((s[f] for s in v.values()),Fraction(0)) if all(s[f] is not None for s in v.values()) else None for v in (a,b))
            result[f] = (x,y,None if x is None or y is None else y-x)
        return result
