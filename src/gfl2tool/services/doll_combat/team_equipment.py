"""Explicit reviewed equipment hit effects; no inventory or trigger inference."""
from copy import deepcopy
from decimal import Decimal

from ..combat_effect_rules import (
    _DAMAGE_CHANNELS, _STATE_KEYS, required_effect_state_fields, resolve_combat_effects,
)
from ..combat_remolding_effects import (
    aggregate_remolding_option_ids, required_plan_remolding_fields, resolve_plan_remolding,
)
from ..combat_effect_sequence import _side, _advance_state, _TIMERS
from ..combat_remolding_auxiliary import auxiliary_remolding_rules
from .receipts import _int, _shape
from .buff_active_data import merge_debuff_observations

EQUIPMENT_EVENTS = frozenset(('team_equipment_loadout', 'team_equipment_hit',
                              'team_equipment_state_start', 'team_equipment_state_event'))
_DIRECT = {**dict.fromkeys(_DAMAGE_CHANNELS, 'damage_bonus_percent'),
           'crit_mult': 'crit_damage_bonus_pp', 'crit_rate': 'crit_rate_bonus_pp',
           'attack_buff': 'attack_buff_percent'}


class TeamEquipment:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.loadouts = {}
        self.hits = {}
        self.states = {}
        self.used_kill_observations = set()

    def apply(self, e, turn, hit_ids, *, enemy=None):
        n = e['occurrence']
        unit = _int(e.get('unit_id'), 1, 1000000, '장비 장착 인형')
        if unit not in self.roster:
            raise ValueError('제대원 장비 장착 필요')
        if e['event'] == 'team_equipment_loadout':
            _shape(e, ('event', 'occurrence', 'unit_id', 'weapon_skill_id', 'set_skill_id', 'rolled_option_ids'))
            if unit in self.loadouts or any(r['hit']['attacker_id'] == unit for r in hit_ids.values()):
                raise ValueError('첫 타격 전 장비 1회 등록 필요')
            weapon, attachment = e['weapon_skill_id'], e['set_skill_id']
            required = set(required_effect_state_fields(weapon, attachment))
            rows = aggregate_remolding_option_ids(e['rolled_option_ids'])
            ids = [r['option_id'] for r in rows]
            required.update(required_plan_remolding_fields(ids))
            required.update(_STATE_KEYS)
            required -= {'element', 'damage_kind', 'hit_weakness_count'}
            self.loadouts[unit] = dict(weapon_skill_id=weapon, set_skill_id=attachment,
                                      rolled_option_ids=list(e['rolled_option_ids']),
                                      remolding_levels=rows, required_state_fields=sorted(required))
            return dict(unit_id=unit, loadout=deepcopy(self.loadouts[unit]))
        if e['event'] == 'team_equipment_state_start':
            _shape(e, ('event', 'occurrence', 'unit_id', 'initial_counters', 'initial_timers'))
            if (unit not in self.loadouts or unit in self.states or
                    any(r['hit']['attacker_id'] == unit for r in hit_ids.values())):
                raise ValueError('첫 타격 전 장비 상태 1회 등록 필요')
            loadout = self.loadouts[unit]
            required = required_effect_state_fields(loadout['weapon_skill_id'], loadout['set_skill_id'])
            ids, counters, caps, timers = _side(dict(
                weapon_skill_id=loadout['weapon_skill_id'], set_skill_id=loadout['set_skill_id'],
                initial_counters=e['initial_counters'], initial_timers=e['initial_timers']))
            if set(timers) != required.keys() & _TIMERS.keys() or not (counters or timers):
                raise ValueError('재생 대상 장비 스택 및 지속 효과 초기 상태 필요')
            self.states[unit] = dict(ids=ids, counters=counters, caps=caps, timers=timers)
            return dict(unit_id=unit, equipment_state=deepcopy(self.states[unit]))
        if e['event'] == 'team_equipment_state_event':
            _shape(e, ('event', 'occurrence', 'unit_id', 'transition') + (('kill_observation',) if 'kill_observation' in e else ()))
            if unit not in self.states or not turn:
                raise ValueError('장비 상태 및 확인된 턴 필요')
            state = self.states[unit]
            before = deepcopy(state)
            kill = None
            if 'kill_observation' in e:
                k = _int(e['kill_observation'], 1, n-1, '처치 관측 번호')
                if (enemy is None or e['transition'] != 'kill_damage_stack_gained'
                        or k in self.used_kill_observations):
                    raise ValueError('미사용 처치 관측과 처치 스택 획득 필요')
                kill = enemy.linked_kill(k, unit, turn)
            _advance_state(state['ids'], state['counters'], state['caps'], state['timers'], [e['transition']])
            result = dict(unit_id=unit, equipment_state_before=before, equipment_state=deepcopy(state))
            if kill is not None:
                self.used_kill_observations.add(k)
                result.update(kill_observation=k, trigger_hit=kill['trigger_hit'], target_id=kill['target_id'],
                              provenance='declared_kill_stack_transition', automatic_rule_confirmed=False)
            return result
        fields = ('event', 'occurrence', 'unit_id', 'hit_occurrence', 'state', 'confirmed_no_overlap')
        _shape(e, fields + tuple(k for k in ('aura_providers','derive_observed') if k in e))
        hit_id = _int(e['hit_occurrence'], 1, n-1, '장비 효과 타격')
        origin = hit_ids.get(hit_id)
        if (unit not in self.loadouts or origin is None or origin['turn'] != turn or
                origin['hit']['attacker_id'] != unit or hit_id in self.hits):
            raise ValueError('같은 턴의 미확인 장착자 타격 필요')
        record = self.resolve_hit(unit, hit_id, origin, e)
        self.hits[hit_id] = record
        return deepcopy(record)

    def resolve_hit(self, unit, hit_id, origin, e):
        """Resolve from a hit-time snapshot without mutating the direct hit ledger."""
        if unit not in self.loadouts:
            raise ValueError('장비 장착 등록 필요')
        # There is no complete ID mapping from weapon/set rules to live buff IDs.
        # Never silently assume the panel, manual effects or active buffs exclude them.
        if e['confirmed_no_overlap'] is not True:
            raise ValueError('장비 효과와 패널·기타 효과·키·활성 버프의 중복 없음 확인 필요')
        loadout = self.loadouts[unit]
        state = e['state']
        snapshot = origin.get('equipment_state_snapshot', {})
        expected = set(loadout['required_state_fields']) - snapshot.keys()
        debuff_evidence = {}
        if 'derive_observed' in e:
            if e['derive_observed'] is not True or not isinstance(state, dict):
                raise ValueError('관측 상태 자동 연결 true 필요')
            observed = origin.get('equipment_observations', {}) | origin.get('exact_hp_observation', {})
            for k, v in observed.items():
                if k in expected and k in state and (type(state[k]) is not type(v) or state[k] != v):
                    raise ValueError('타격 시점 관측과 장비 입력 불일치')
            state = dict(state, **{k:v for k,v in observed.items() if k in expected})
            state, debuff_evidence = merge_debuff_observations(state, expected, origin.get('reviewed_debuff_evidence', {}))
        if not isinstance(state, dict) or set(state) != expected:
            raise ValueError('장비 타격 상태 필드 불일치')
        state = dict(state, **snapshot)
        target_hp = origin.get('exact_hp_observation', {}).get('target_hp_permille')
        if target_hp is not None and 'target_hp_permille' in state and (
                type(state['target_hp_permille']) is not int or state['target_hp_permille'] != target_hp):
            raise ValueError('타격 시점 적 체력 관측과 장비 입력 불일치')
        if any(state[k] is not value for k, value in origin.get('equipment_observations', {}).items() if k in state):
            raise ValueError('장비 타격 상태와 타격 시점 생존·안정 관측 불일치')
        h = origin['hit']
        context = dict(state, element=h['element'], damage_kind=h['attack_type'])
        weapon, attachment = loadout['weapon_skill_id'], loadout['set_skill_id']
        required = required_effect_state_fields(weapon, attachment)
        equipment_context = {k: context[k] for k in _STATE_KEYS | (required.keys()-{'hit_weakness_count'})}
        if 'hit_weakness_count' in required:
            equipment_context['hit_weakness_count'] = h['weakness_count']
        # Validate remolding-only observations via the common state's ranges too.
        for k in ('active_skill', 'target_stability_broken', 'target_distance'):
            if k in context:
                equipment_context[k] = context[k]
        rows = resolve_combat_effects(revision=self.revision, weapon_skill_id=weapon,
                                     set_skill_id=attachment, state=equipment_context)
        remolding = resolve_plan_remolding(revision=self.revision, stacking_model='assume_additive',
                                          ids=[r['option_id'] for r in loadout['remolding_levels']], state=context)
        effects = dict(remolding['assumed_additive_totals'])
        ignored = []
        ignore = Decimal(0)
        for row in rows:
            if not row['active']:
                continue
            channel = row['channel']
            if channel == 'defense_ignore':
                ignore += row['percent']
            elif channel in _DIRECT:
                dest = _DIRECT[channel]
                effects[dest] = effects.get(dest, Decimal(0)) + row['percent']
            else:
                ignored.append(row)
        auras = []
        if 'aura_providers' in e:
            providers = e['aura_providers']
            candidates = origin.get('equipment_aura_candidates', {})
            if not isinstance(providers, dict) or set(providers) - candidates.keys():
                raise ValueError('타격 시점에 존재하는 오라 그룹 필요')
            for group, source in sorted(providers.items()):
                source = _int(source, 1, 1000000, '오라 제공자')
                if source not in candidates[group]:
                    raise ValueError('타격 시점에 확인된 다른 아군 오라 제공자 필요')
                row = deepcopy(candidates[group][source])
                condition = row['condition']
                active = all(context.get(key) == value for key, value in condition.items())
                row.update(group=group, provider_id=source, active=active)
                if active and 'damage_bonus_percent' in row['channels']:
                    effects['damage_bonus_percent'] = effects.get('damage_bonus_percent', Decimal(0)) + Decimal(row['channels']['damage_bonus_percent'])/10
                auras.append(row)
        if ignore > 100:
            raise ValueError('장비 방어 무시 합계 100% 초과')
        record = dict(unit_id=unit, hit_occurrence=hit_id, state=context,
                      equipment_effects=rows, remolding_effects=remolding,
                      excluded_active_effects=ignored, applied_effects=effects,
                      defense_ignore_percent=ignore, confirmed_no_overlap=True)
        if debuff_evidence:
            record['reviewed_debuff_evidence'] = deepcopy(debuff_evidence)
        if 'aura_providers' in e:
            record['ally_aura_receipts'] = auras
        return record

    def snapshot(self, unit):
        state = self.states.get(unit)
        if state is None:
            return {}
        return dict(state['counters'], **{key: value > 0 for key, value in state['timers'].items()})

    def aura_candidates(self, receiver, allies):
        if receiver not in self.loadouts:
            return {}
        rules = auxiliary_remolding_rules()
        groups = {}
        for source, loadout in self.loadouts.items():
            if source == receiver or (source in allies and allies[source]['hp'] == 0):
                continue
            for row in loadout['remolding_levels']:
                oid = row['option_id']
                rule = rules.get(oid)
                if rule and rule['scope'] == 'nonstacking_ally_aura':
                    groups.setdefault(str(oid//100), {})[source] = dict(option_id=oid, **rule)
        return groups

    def damage_receipts(self, hit_ids):
        for n, origin in hit_ids.items():
            if origin['hit']['attacker_id'] in self.loadouts and n not in self.hits:
                raise ValueError('등록된 장비 장착자의 모든 타격에 효과 확인 필요')
        return {hit_ids[n]['index']: r for n, r in self.hits.items()}
