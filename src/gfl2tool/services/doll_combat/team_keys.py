"""Equipped-key receipts and opt-in observed-state predicates; no game callbacks."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import key_confirmation_template, resolve_key_effects, unmodeled_key_ids
from .registry import HIT_GUARDS, KEY_EFFECTS, OBSERVED_KEY_PREDICATES
from .receipts import _int, _shape, _bool

KEY_EVENTS = frozenset(('team_key_loadout', 'team_key_hit', 'team_ally_key_hit'))
CHANNELS = {'hit_damage': 'damage_bonus_percent', 'target_damage_taken': 'damage_bonus_percent',
            'outround_dam': 'damage_bonus_percent', 'aoe_dam': 'damage_bonus_percent',
            'crit_mult': 'crit_damage_bonus_pp', 'crit_rate': 'crit_rate_bonus_pp',
            'attack_buff': 'attack_buff_percent'}
# Explicit recipient rules only. Magnitudes remain in their owner modules.
ALLY_RULES = {901040: (10400907, None, 'support_attack'),
              206903: (106909031, 'fire', None),
              207102: (107109021, 'acid', None),
              208001: (10800901, 'physical', 'out_of_turn'),
              921065: (1065080827, 'ice', None)}
BOOL_GUARDS = frozenset(('out_of_turn', 'melee', 'target_defense_debuff', 'target_water_debuff', 'target_boss'))


def _observed_predicate(name, state, hit, guards=None, skill_category=None):
    """Only reviewed binary predicates; missing operands are not False."""
    # Geometry, turn ownership and status classification are explicit per-hit
    # guards, never guessed from replay event names or absence of a buff.
    # A reviewed active defense debuff is positive evidence only.
    guard_fields = {'out_of_turn': 'out_of_turn', 'melee': 'melee',
                    'target_defense_debuff': 'target_defense_debuff',
                    'target_water_debuff': 'target_water_debuff',
                    'target_not_boss': 'target_boss'}
    if name in guard_fields:
        field = guard_fields[name]
        if guards is None or field not in guards:
            raise ValueError('키 자동 판정에 필요한 타격 직전 관측 없음: ' + name)
        value = guards[field]
        evidence = {field: value}
        if field == 'target_defense_debuff' and state.get(field) is True:
            evidence.update(state['target_defense_debuff_evidence'])
        return (not value if name == 'target_not_boss' else value), evidence
    if name in ('basic_attack', 'ultimate_attack'):
        if skill_category is None:
            raise ValueError('키 자동 판정에 필요한 타격 직전 관측 없음: ' + name)
        return skill_category == (3 if name == 'basic_attack' else 5), {
            'skill_id': hit['selection']['skill_id'], 'source_skill_category': skill_category}
    fields = {
        'target_stability_lower': ('target_stability', 'self_stability'),
        'target_broken': ('target_broken',),
        'target_hp_not_full': ('target_hp_not_full',),
        'self_hp_above_80': ('self_hp', 'self_max_hp'),
        'self_hp_full': ('self_hp', 'self_max_hp'),
        'target_stability_positive': ('target_stability',),
        'target_broken_water': ('target_broken',),
        'target_shield_elemental': ('target_shield',),
        'target_hp_higher': ('target_hp', 'self_hp'),
        'self_shield_fire': ('self_shield',),
        'self_shield_ice_fire': ('self_shield',),
    }[name]
    elements = {
        'target_broken_water': ('water',),
        'target_shield_elemental': ('fire', 'ice', 'acid', 'electric', 'water'),
        'self_shield_fire': ('fire',),
        'self_shield_ice_fire': ('ice', 'fire'),
    }.get(name)
    # Known incompatible element makes the conjunction false even without HP.
    if elements is not None and hit['element'] not in elements:
        return False, {'element': hit['element']}
    if not all(f in state for f in fields):
        raise ValueError('키 자동 판정에 필요한 타격 직전 관측 없음: ' + name)
    values = {f: state[f] for f in fields}
    if name == 'target_stability_lower':
        result = values['target_stability'] < values['self_stability']
    elif name == 'target_stability_positive':
        result = values['target_stability'] > 0
    elif name == 'self_hp_above_80':
        result = Fraction(values['self_hp']) * 5 > Fraction(values['self_max_hp']) * 4
    elif name == 'self_hp_full':
        result = values['self_hp'] == values['self_max_hp']
    elif name == 'target_hp_higher':
        result = values['target_hp'] > values['self_hp']
    elif name in ('target_shield_elemental', 'self_shield_fire', 'self_shield_ice_fire'):
        result = values[fields[0]] > 0
    else:
        result = values[fields[0]]
    if elements is not None:
        values['element'] = hit['element']
    return result, values


def derived_key_hit_receipts(hits):
    """Compact provenance for branch snapshots, excluding callback-only damage."""
    return [dict(hit_occurrence=h['key_receipt']['hit_occurrence'],
                 unit_id=h['attacker_id'], target_id=h['target_id'],
                 derived_confirmations=deepcopy(h['key_receipt']['derived_confirmations']))
            for h in hits if h.get('key_receipt', {}).get('derived_confirmations')]


class TeamKeys:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.loadouts = {}
        self.hits = {}
        self.ally_hits = {}

    def validate_resource_keys(self, unit, key_ids):
        if unit in self.loadouts and Counter(key_ids) != Counter(self.loadouts[unit]['key_ids']):
            raise ValueError('키 장착 목록과 지수 원장의 키 불일치')

    def apply(self, e, turn, hit_ids, resources):
        kind, n = e['event'], e['occurrence']
        unit = _int(e.get('unit_id'), 1, 1000000, '키 장착 인형')
        if unit not in self.roster:
            raise ValueError('제대원 키 장착 필요')
        if kind == 'team_key_loadout':
            _shape(e, ('event', 'occurrence', 'unit_id', 'key_ids'))
            ids = e['key_ids']
            template = key_confirmation_template(ids)
            if unit in self.loadouts or any(r['hit']['attacker_id'] == unit for r in hit_ids.values()):
                raise ValueError('첫 타격 전 장착 키 1회 등록 필요')
            if any(KEY_CATALOG[k][0] != 2 and KEY_CATALOG[k][3] != self.roster[unit]['doll_id'] for k in ids):
                raise ValueError('인형 전용 키 소유자 불일치')
            if unit in resources.initial and Counter(ids) != Counter(resources.initial[unit]['key_ids']):
                raise ValueError('키 장착 목록과 지수 원장의 키 불일치')
            self.loadouts[unit] = dict(key_ids=list(ids), confirmation_template=template,
                                      unmodeled_key_ids=unmodeled_key_ids(ids),
                                      observed_predicate_effects={f'{k}:{OBSERVED_KEY_PREDICATES[k][0]}': OBSERVED_KEY_PREDICATES[k][1]
                                                                  for k in ids if k in OBSERVED_KEY_PREDICATES})
            return dict(unit_id=unit, loadout=deepcopy(self.loadouts[unit]))
        if kind == 'team_ally_key_hit':
            return self._ally_hit(e, turn, hit_ids)
        _shape(e, ('event', 'occurrence', 'unit_id', 'hit_occurrence', 'confirmations', 'guard_state') + (('derive_observed',) if 'derive_observed' in e else ()))
        hit_id = _int(e['hit_occurrence'], 1, n-1, '키 적용 타격')
        origin = hit_ids.get(hit_id)
        if (unit not in self.loadouts or origin is None or origin['turn'] != turn or
                origin['hit']['attacker_id'] != unit or hit_id in self.hits):
            raise ValueError('같은 턴의 미확인 장착자 타격 필요')
        record = self.resolve_hit(unit, hit_id, origin, e)
        self.hits[hit_id] = record
        return deepcopy(record)

    def resolve_hit(self, unit, hit_id, origin, e):
        """Resolve a snapshot without registering a direct hit."""
        if unit not in self.loadouts:
            raise ValueError('키 장착 등록 필요')
        ids = self.loadouts[unit]['key_ids']
        state = e['guard_state']
        # Actual element and damage kind are immutable properties of this hit.
        # Other guard inputs are explicit observations, never guessed from IDs.
        allowed = {field for kid in ids for field, *_ in HIT_GUARDS.get(kid, ())} - {'element', 'damage_kind'}
        if 'derive_observed' in e:
            if e['derive_observed'] is not True or not isinstance(state, dict):
                raise ValueError('관측 상태 자동 연결 true 필요')
            observed = origin.get('exact_hp_observation', {})
            for k, v in observed.items():
                if k in allowed and k in state and (type(state[k]) is not type(v) or state[k] != v):
                    raise ValueError('타격 시점 관측과 키 입력 불일치')
            state = dict(state, **{k:v for k,v in observed.items() if k in allowed})
            if ('target_defense_debuff' in allowed and
                    origin.get('key_predicate_snapshot', {}).get('target_defense_debuff') is True):
                if 'target_defense_debuff' in state and state['target_defense_debuff'] is not True:
                    raise ValueError('타격 시점 버프 관측과 키 입력 불일치')
                state['target_defense_debuff'] = True
        if not isinstance(state, dict) or set(state) - allowed:
            raise ValueError('키 타격 조건 입력 오류')
        for field, value in state.items():
            if field in BOOL_GUARDS:
                _bool(value)
            elif field == 'hp_permille':
                _int(value, 0, 1000, '체력 비율')
            else:
                raise ValueError('지원하지 않는 키 타격 조건')
        confirmations = e['confirmations']
        if not isinstance(confirmations, dict) or set(confirmations) != set(self.loadouts[unit]['confirmation_template']):
            raise ValueError('모든 키 효과 발동 확인 필요')
        derived = []
        exact_guard = None
        confirmations = dict(confirmations)
        for kid in ids:
            rule = OBSERVED_KEY_PREDICATES.get(kid)
            if rule is None:
                continue
            bid, predicate = rule
            effect_id = f'{kid}:{bid}'
            if confirmations[effect_id] is not None:
                continue
            if e.get('derive_observed') is not True:
                raise ValueError('키 효과 자동 판정은 derive_observed true 필요')
            active, evidence = _observed_predicate(predicate, origin.get('key_predicate_snapshot', {}), origin['hit'],
                                                   state, origin.get('source_skill_category'))
            if predicate in ('self_hp_above_80', 'self_hp_full'):
                exact_guard = Fraction(evidence['self_hp']) * 1000 / Fraction(evidence['self_max_hp'])
                if 'hp_permille' in state and state['hp_permille'] != exact_guard:
                    raise ValueError('타격 시점 관측과 키 입력 불일치')
            confirmations[effect_id] = active
            derived.append(dict(effect_id=effect_id, predicate=predicate, active=active,
                                observed_inputs=evidence, runtime_activation_confirmed=False))
        # Explicitly require non-derived guard values for active effects, even
        # where the older resolver intentionally tolerated absent observations.
        for kid in ids:
            if any(v for k, v in confirmations.items() if k.startswith(f'{kid}:')):
                needed = {f for f, *_ in HIT_GUARDS.get(kid, ())} - {'element', 'damage_kind'}
                available = set(state)
                if exact_guard is not None and kid in (200904, 203705):
                    available.add('hp_permille')
                if not needed <= available:
                    raise ValueError('활성 키 효과의 타격 조건 관측 필요')
        h = origin['hit']
        context = dict(state, element=h['element'], damage_kind=h['attack_type'])
        # Exact rational guard is internal only: do not invent a rounded
        # permille or expose a non-JSON Fraction in the receipt.
        guard_context = dict(context, hp_permille=exact_guard) if exact_guard is not None else context
        result = resolve_key_effects(revision=self.revision, key_ids=ids, confirmations=confirmations, hit_state=guard_context)
        effects = {}
        ignore = Decimal(0)
        for row in result['effects']:
            if not row['active'] or not row['included_in_hit']:
                continue
            channel = row['channel']
            if channel == 'defense_ignore':
                ignore += row['percent']
            else:
                dest = CHANNELS[channel]
                effects[dest] = effects.get(dest, Decimal(0)) + row['percent']
        if ignore > 100:
            raise ValueError('키 방어 무시 합계 100% 초과; 중첩 미확정')
        record = dict(unit_id=unit, hit_occurrence=hit_id, guard_state=context,
                      key_effects=result, applied_effects=effects, defense_ignore_percent=ignore)
        if derived:
            record['derived_confirmations'] = derived
        return record

    def ally_candidates(self, recipient, allies):
        return {u: [kid for kid in row['key_ids'] if kid in ALLY_RULES]
                for u,row in self.loadouts.items() if u != recipient and (u not in allies or allies[u]['hp'] > 0)}

    def _ally_hit(self, e, turn, hit_ids):
        _shape(e, ('event','occurrence','unit_id','hit_occurrence','receipts','confirmed_no_overlap'))
        u, n = e['unit_id'], e['occurrence']
        hit_id = _int(e['hit_occurrence'],1,n-1,'아군 키 수신 타격')
        origin = hit_ids.get(hit_id)
        if (origin is None or origin['turn'] != turn or origin['hit']['attacker_id'] != u
                or hit_id in self.ally_hits or e['confirmed_no_overlap'] is not True):
            raise ValueError('같은 턴의 미확인 수신 타격 및 중복 없음 확인 필요')
        receipts = e['receipts']
        if not isinstance(receipts,list) or not 1 <= len(receipts) <= len(ALLY_RULES):
            raise ValueError('확인된 아군 키 수신 목록 필요')
        candidates = origin['ally_key_candidates']
        seen, rows, state = set(), [], {}
        damage, ignore = Decimal(0), Decimal(0)
        for rec in receipts:
            _shape(rec, ('provider_id','key_id','condition_confirmed','state'))
            p = _int(rec['provider_id'],1,1000000,'키 제공자')
            k = _int(rec['key_id'],1,1000000,'제공 키')
            if k not in candidates.get(p,[]) or k in seen or rec['condition_confirmed'] is not True:
                raise ValueError('타격 시점에 장착된 다른 아군 키 및 단일 확인 제공자 필요')
            bid, element, guard = ALLY_RULES[k]
            expected_fields = {guard} if guard else set()
            if (not isinstance(rec['state'],dict) or set(rec['state']) != expected_fields
                    or any(v is not True for v in rec['state'].values())
                    or (element is not None and origin['hit']['element'] != element)):
                raise ValueError('아군 키 효과와 타격 조건 불일치')
            seen.add(k)
            state.update(rec['state'])
            _, prop, units, channel, cap, label = next(r for r in KEY_EFFECTS[k] if r[0] == bid)
            if cap != 1 or channel not in ('ally_damage_auxiliary','ally_defense_ignore_auxiliary'):
                raise ValueError('아군 키 단일 수신 규칙 불일치')
            amount = Decimal(abs(units))/10
            if channel == 'ally_damage_auxiliary':
                damage += amount
            else:
                ignore += amount
            rows.append(dict(provider_id=p,key_id=k,buff_id=bid,property=prop,channel=channel,percent=amount,condition=label))
        record = dict(unit_id=u,hit_occurrence=hit_id,receipts=rows,state=state,
                      applied_effects={'damage_bonus_percent':damage},defense_ignore_percent=ignore,confirmed_no_overlap=True)
        self.ally_hits[hit_id] = record
        return deepcopy(record)

    def ally_damage_receipts(self, hit_ids):
        return {hit_ids[n]['index']:r for n,r in self.ally_hits.items()}

    def damage_receipts(self, hit_ids):
        for n, origin in hit_ids.items():
            if origin['hit']['attacker_id'] in self.loadouts and n not in self.hits:
                raise ValueError('등록된 장착자의 모든 타격에 키 효과 확인 필요')
        return {hit_ids[n]['index']: r for n, r in self.hits.items()}
