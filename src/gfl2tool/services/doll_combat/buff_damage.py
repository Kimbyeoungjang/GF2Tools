"""Observed team buff snapshots -> explicitly hypothetical single-component damage.

This bridge does not execute skills, infer targets or mutate account/optimizer data.
"""
from decimal import Decimal, localcontext, getcontext
from contextvars import ContextVar
from contextlib import contextmanager
from functools import lru_cache
from types import MappingProxyType
from .team_replay_memo import _freeze

from ..combat_replay_limits import replay_event_limit
from ..combat_formula_research import _number
from ..combat_scenarios import _EFFECTS, _hit, _panel
from .active_buffs import replay_team_buffs
from .damage import _selection
from .direct_receipts import affine_receipts
from .profile import _identity, _rank_catalog
from .receipts import _int, _shape
from .reference_scalars import REFERENCE_BASIS_FIELD, resolve_reference_scalars
from .skill_sources import direct_skill_category
from .liushih_coefficients import select_liushih_basic, project_liushih_single

MODEL = 'assume_additive_partial_atk_scaled'
ELEMENTS = ('physical', 'fire', 'ice', 'acid', 'water', 'electric')
ATTACK_TYPES = ('single', 'area')


@lru_cache(maxsize=32)
def _projection_channels(role, element, attack_type):
    # Only the static channel routing is shared, not active state or receipts.
    return MappingProxyType({'attack_percent': 'attack_buff_percent', 'attack_flat': 'attack_flat',
                 'critical_rate_pp': 'crit_rate_bonus_pp',
                 'critical_damage_pp': 'crit_damage_bonus_pp',
                 'outgoing_damage_percent': 'damage_bonus_percent',
                 f'outgoing_{element}_percent': 'damage_bonus_percent',
                 f'outgoing_{attack_type}_damage_percent': 'damage_bonus_percent'}
                if role == 'attacker' else
                {'defense_percent': 'defense_percent', 'defense_flat': 'defense_flat',
                 'incoming_damage_percent': 'damage_bonus_percent',
                 f'incoming_{element}_percent': 'damage_bonus_percent',
                 f'incoming_{attack_type}_damage_percent': 'damage_bonus_percent'})


def _project(row, *, role, element, attack_type, skill_category=None):
    """Refuse an unresolved active state, even if its channel might be irrelevant."""
    if row is None:
        return {}, [], []
    if row['additive_scalar_subset'] is None:
        raise ValueError(f"수신 대상 {row['recipient_id']}: 미해석 버프 또는 중첩 충돌")
    channels = _projection_channels(role, element, attack_type)
    totals, applied, excluded = {}, [], []
    for buff in row['active_buffs']:
        for scalar in buff['scalar_subset']:
            ch = scalar['channel']
            record = dict(buff_id=buff['buff_id'], source_unit_id=buff['source_unit_id'],
                          role=role, **scalar)
            if ch not in channels:
                excluded.append(dict(record, reason='not_applicable_to_selected_direct_hp_component'))
                continue
            dest = channels[ch]
            totals[dest] = totals.get(dest, Decimal(0)) + scalar['value']
            applied.append(dict(record, destination=dest))
        for scalar in buff.get('conditional_scalar_subset', ()):
            record = dict(buff_id=buff['buff_id'], source_unit_id=buff['source_unit_id'],
                          role=role, **scalar)
            if role != 'attacker':
                excluded.append(dict(record, reason='not_applicable_to_target'))
                continue
            if skill_category not in (2, 3, 4, 5):
                raise ValueError('조건부 버프: 확인된 직접 스킬 분류 필요; 후속 공격 상속 미지원')
            if skill_category != scalar['required_skill_category']:
                excluded.append(dict(record, reason='direct_skill_category_mismatch', source_skill_category=skill_category))
                continue
            dest = channels[scalar['channel']]
            totals[dest] = totals.get(dest, Decimal(0)) + scalar['value']
            applied.append(dict(record, destination=dest, source_skill_category=skill_category))
    return totals, applied, excluded


def _select_component(revision, member, selection):
    if 'liushih_initial_attack' in selection:
        return select_liushih_basic(member, selection)
    # RC158 affine terms require confirmed raw operands, not guessed stack counts.
    if 'source_buff_counts' not in selection:
        return _selection(revision, member['doll_id'], selection)
    _shape(selection, ('rank', 'skill_id', 'source_buff_counts'))
    module = _identity(revision, member['doll_id'], member['rank'])
    grades, _ = _rank_catalog()
    allowed = {r['skill_id'] for r in grades[member['doll_id'], member['rank']]}
    result = affine_receipts(module, allowed, dict(skill_id=selection['skill_id'],
                             source_buff_counts=selection['source_buff_counts']), member['rank'])
    components = [r for r in result['components'] if r['kind'] == 'attack_coefficient']
    if not components:
        raise ValueError('검토된 공격 계수 계산식 없음')
    return dict(mode='affine_raw_candidate', components=[r['multiplier'] for r in components],
                damage_bonus_percent=Decimal(0), source=components)


_search_price = ContextVar('search_numeric_price', default=None)


@contextmanager
def _use_search_price(price):
    token = _search_price.set(price)
    try:
        yield
    finally:
        _search_price.reset(token)


def _numeric_input_key(value):
    # Most pricing inputs are flat dicts with string keys. Retain insertion
    # order, exact scalar types and Decimal representation, as in _freeze.
    if type(value) is dict and all(type(k) is str for k in value):
        return dict, tuple(((str, k), _freeze(v)) for k, v in value.items())
    return _freeze(value)


def _hit_memo(max_entries=128):
    """Comparison-local exact numeric memo; never bypass hit/receipt validation.

    Results contain immutable numeric scalars only. Keep separate dictionaries
    and fail open to the original validator for unsupported key types.
    """
    entries = {}

    def price(panel, common, effects, *, flat_attack=Decimal(0)):
        if max_entries <= 0:
            return _hit(panel, common, effects, flat_attack=flat_attack)
        try:
            ctx = getcontext()
            settings = (ctx.prec, ctx.rounding, ctx.Emin, ctx.Emax, ctx.clamp,
                        tuple(ctx.traps.items()))
            key = (settings, *(_numeric_input_key(v) for v in (panel, common, effects, flat_attack)))
        except TypeError:
            return _hit(panel, common, effects, flat_attack=flat_attack)
        if key in entries:
            return entries[key].copy()
        result = _hit(panel, common, effects, flat_attack=flat_attack)
        if len(entries) < max_entries:
            entries[key] = result.copy()
        return result

    return price


def compare_team_buff_damage(*, revision, members, model, events, hits):
    return _compare_team_buff_damage(revision=revision, members=members, model=model, events=events, hits=hits)


def _compare_team_buff_damage(*, revision, members, model, events, hits, resolved=None, allow_empty=False, key_receipts=None, equipment_receipts=None, phenomenon_receipts=None, ally_key_receipts=None, ally_ice_proofs=None, makiatto_direct_proofs=None, reference_seen=None, _validated_buff_replay=None):
    """Each hit references an exact replay snapshot and a rank-bound component.

    Inputs are pre-buff panel/defense and other resolved effects excluding the
    selected buff subset and selected skill bonus. The additive treatment of
    incoming/outgoing damage and base defense percentages is a research model.
    """
    if model != MODEL:
        raise ValueError('부분 버프·공격력 기반 합연산 연구 가정 선택 필요')
    replay = (_validated_buff_replay if _validated_buff_replay is not None else
              replay_team_buffs(revision=revision, members=members,
                                summation_model='assume_additive', events=events))
    roster = {m['unit_id']: m for m in members}
    snapshots = {0: {}}
    for step in replay['history']:
        snapshots[step['occurrence']] = {r['recipient_id']: r for r in step['recipients']}
    if not isinstance(hits, list) or not (0 if allow_empty else 1) <= len(hits) <= replay_event_limit():
        raise ValueError(f'확인된 타격 1~{replay_event_limit()}개 필요')
    rows = []
    critical_probabilities = []
    previous = 0
    reference_seen = dict(reference_seen or {})
    with localcontext() as ctx:
        ctx.prec = 256
        price_hit = _search_price.get() or _hit_memo()
        for hit_index, h in enumerate(hits):
            _shape(h, ('after_occurrence', 'attacker_id', 'target_id', 'selection',
                       'component_index', 'element', 'attack_type', 'panel',
                       'target_base_defense', 'weakness_count', 'cover_multiplier', 'other_effects')
                   + ((REFERENCE_BASIS_FIELD,) if isinstance(h, dict) and REFERENCE_BASIS_FIELD in h else ()))
            occurrence = _int(h['after_occurrence'], previous, 1000000, '타격 시점')
            if occurrence not in snapshots:
                raise ValueError('실제 재생된 이벤트 번호 또는 시작 시점 0 필요')
            previous = occurrence
            attacker = _int(h['attacker_id'], 1, 1000000, '공격자')
            target = _int(h['target_id'], 1, 1000000, '피격자')
            if attacker not in roster or attacker == target:
                raise ValueError('제대 공격자와 별도 피격자 필요')
            if h['element'] not in ELEMENTS or h['attack_type'] not in ATTACK_TYPES:
                raise ValueError('확인된 피해 속성과 단일/범위 분류 필요')
            member = roster[attacker]
            selection = h['selection']
            if not isinstance(selection, dict) or type(selection.get('rank')) is not int or selection['rank'] != member['rank']:
                raise ValueError('공격자 돌파와 스킬 선택 불일치')
            receipt = (resolved or {}).get(hit_index)
            if receipt is not None and 'liushih_initial_attack' in selection:
                raise ValueError('류시 표시 계수는 직접 타격에만 사용 가능')
            selected = _select_component(revision, member, selection) if receipt is None else receipt['selection']
            # Component index is explicit: no inferred hit count or extra attack.
            index = _int(h['component_index'], 0, len(selected['components'])-1, '타격 구성 번호')
            panel = _panel(h['panel'])
            defense = _number(h['target_base_defense'], '버프 적용 전 방어력')
            _shape(h['other_effects'], _EFFECTS)
            manual = {k: _number(v, k) for k, v in h['other_effects'].items()}
            manual['damage_bonus_percent'] += selected['damage_bonus_percent']
            if receipt is not None:
                for channel, amount in receipt['effects'].items():
                    manual[channel] += amount
            common = dict(target_defense=defense, skill_multiplier=selected['components'][index],
                          weakness_count=h['weakness_count'], cover_multiplier=h['cover_multiplier'])
            snapshot = snapshots[occurrence]
            if REFERENCE_BASIS_FIELD in h:
                snapshot = resolve_reference_scalars(snapshot, (attacker, target), h[REFERENCE_BASIS_FIELD], reference_seen)
            liushih = selected['mode'] == 'liushih_display_additive_candidate'
            liushih_stack = None
            adjusted_multiplier = common['skill_multiplier']
            liushih_crit = Decimal(0)
            if liushih:
                if h['element'] != 'water' or h['attack_type'] != 'single':
                    raise ValueError('류시 일반공격은 단일 탁류 피해 필요')
                basis_key = (attacker, 'initial_attack')
                initial = selected['source']['initial_attack']
                if basis_key in reference_seen and reference_seen[basis_key] != initial:
                    raise ValueError('동일 초기/기초 능력치 입력 불일치')
                reference_seen[basis_key] = initial
                projected, adjusted_multiplier, liushih_crit, liushih_stack = project_liushih_single(
                    snapshot.get(attacker), attacker=attacker, rank=member['rank'], multiplier=adjusted_multiplier)
            key = (key_receipts or {}).get(hit_index)
            ignore = Decimal(0)
            if key is not None:
                active_ids = {b["buff_id"] for uid in (attacker, target)
                              for b in snapshot.get(uid, {}).get("active_buffs", [])}
                if active_ids & {r["buff_id"] for r in key["key_effects"]["effects"]
                                 if r["active"] and r["included_in_hit"]}:
                    raise ValueError("키와 활성 버프의 동일 버프 중복 합산 미지원")
                for channel, amount in key["applied_effects"].items():
                    manual[channel] += amount
                ignore = key["defense_ignore_percent"]
            equipment = (equipment_receipts or {}).get(hit_index)
            if equipment is not None:
                if key is not None and any(key['guard_state'][field] != equipment['state'][field]
                                           for field in key['guard_state'].keys() & equipment['state'].keys()):
                    raise ValueError('키와 장비 타격 조건 관측 불일치')
                for channel, amount in equipment['applied_effects'].items():
                    manual[channel] += amount
                ignore += equipment['defense_ignore_percent']
                if ignore > 100:
                    raise ValueError('키와 장비 방어 무시 합계 100% 초과; 중첩 미확정')
            phenomenon = (phenomenon_receipts or {}).get(hit_index)
            if phenomenon is not None:
                for previous_receipt, state_key in ((key, 'guard_state'), (equipment, 'state')):
                    if previous_receipt is not None:
                        prior = previous_receipt[state_key]
                        if any(prior[k] != phenomenon['state'][k] for k in prior.keys() & phenomenon['state'].keys()):
                            raise ValueError('현상과 키·장비의 타격 관측 불일치')
                for channel, amount in phenomenon['applied_effects'].items():
                    manual[channel] += amount
                ignore += phenomenon['defense_ignore_percent']
                if ignore > 100:
                    raise ValueError('현상 포함 방어 무시 합계 100% 초과')
            ally_key = (ally_key_receipts or {}).get(hit_index)
            if ally_key is not None:
                active_ids = {b['buff_id'] for uid in (attacker,target)
                              for b in snapshot.get(uid,{}).get('active_buffs',[])}
                if key is not None:
                    active_ids.update(r['buff_id'] for r in key['key_effects']['effects'] if r['active'] and r['included_in_hit'])
                if active_ids & {r['buff_id'] for r in ally_key['receipts']}:
                    raise ValueError('아군 키와 활성 효과의 동일 버프 중복 합산 미지원')
                for prior, field in ((key,'guard_state'),(equipment,'state'),(phenomenon,'state')):
                    if prior is not None and any(prior[field][k] != ally_key['state'][k] for k in prior[field].keys() & ally_key['state'].keys()):
                        raise ValueError('아군 키 타격 조건 관측 불일치')
                for channel, amount in ally_key['applied_effects'].items():
                    manual[channel] += amount
                ignore += ally_key['defense_ignore_percent']
                if ignore > 100:
                    raise ValueError('아군 키 포함 방어 무시 합계 100% 초과')
            category = None
            if receipt is None and (selected['mode'] != 'components' or index == 0):
                category = direct_skill_category(member['doll_id'], member['rank'], selection)
            a, aa, ax = _project(projected if liushih else snapshot.get(attacker), role='attacker', element=h['element'],
                                 attack_type=h['attack_type'], skill_category=category)
            b, ba, bx = _project(snapshot.get(target), role='target', element=h['element'], attack_type=h['attack_type'])
            effects = dict(manual)
            for ch, value in a.items():
                if ch != 'attack_flat':
                    effects[ch] += value
            effects['crit_rate_bonus_pp'] += liushih_crit
            effects['damage_bonus_percent'] += b.get('damage_bonus_percent', 0)
            flat_attack = a.get('attack_flat', Decimal(0))
            effective_defense = defense * (1 + b.get('defense_percent', Decimal(0))/100) + b.get('defense_flat', Decimal(0))
            before_defense = defense * (1 - ignore/100)
            effective_defense *= 1 - ignore/100
            if selected['mode']=='nominal_talis_max_hp':
                # The attack operand carries explicit static max HP, not ATK.
                # Ordinary attack buffs must not scale this basis.
                manual['attack_buff_percent'] = effects['attack_buff_percent'] = Decimal(0)
                flat_attack = Decimal(0)
            before = price_hit(panel, dict(common, target_defense=before_defense), manual)
            after = price_hit(panel, dict(common, target_defense=effective_defense, skill_multiplier=adjusted_multiplier), effects, flat_attack=flat_attack)
            keep = ('normal_hit', 'critical_hit', 'expected_damage')
            rows.append(dict(after_occurrence=occurrence, attacker_id=attacker, target_id=target,
                             doll_id=member['doll_id'], rank=member['rank'], skill_id=selection['skill_id'],
                             component_index=index, component_mode=selected['mode'],
                             affine_source=selected['source'][index] if selected['mode']=='affine_raw_candidate' else None,
                             skill_multiplier=common['skill_multiplier'], element=h['element'], attack_type=h['attack_type'],
                             base_target_defense=defense, projected_target_defense=effective_defense,
                             before={k:before[k] for k in keep}, after={k:after[k] for k in keep},
                             applied_scalars=aa+ba, excluded_scalars=ax+bx,
                             active_buff_ids_by_role={role:[r['buff_id'] for r in snapshot.get(uid, {}).get('active_buffs', [])]
                                                      for role,uid in (('attacker',attacker),('target',target))},
                             resolved_effects=effects))
            ice_proof = (ally_ice_proofs or {}).get(hit_index)
            if ice_proof is not None:
                from .support_alva import ally_ice_overlap_ids
                active_ids = {b['buff_id'] for uid in (attacker, target)
                              for b in snapshot.get(uid, {}).get('active_buffs', [])}
                if key is not None:
                    active_ids.update(r['buff_id'] for r in key['key_effects']['effects'] if r['active'] and r['included_in_hit'])
                if ally_key is not None:
                    active_ids.update(r['buff_id'] for r in ally_key['receipts'])
                if active_ids & ally_ice_overlap_ids(ice_proof) or effects['fixed_damage'] != 0:
                    raise ValueError('앨바 아군 효과 중복 버프 또는 별도 고정 피해 비교 미지원')
                projected_effects = dict(effects)
                projected_effects['damage_bonus_percent'] += Decimal(ice_proof['damage_bonus_permille'])/10
                projected_effects['crit_damage_bonus_pp'] += Decimal(ice_proof['crit_damage_bonus_permille'])/10
                candidate = price_hit(panel, dict(common, target_defense=effective_defense, skill_multiplier=adjusted_multiplier),
                                 projected_effects, flat_attack=flat_attack)
                rows[-1]['alva_ally_ice_projection'] = dict(ice_proof, before={k:after[k] for k in keep},
                    after={k:candidate[k] for k in keep}, projected_effects=projected_effects,
                    critical_probability_used=candidate['critical_probability_used'])
            if liushih:
                rows[-1]['liushih_coefficient_projection'] = dict(selected['source'],
                    before_multiplier=common['skill_multiplier'], after_multiplier=adjusted_multiplier,
                    observed_single_buff=liushih_stack, model='display_additive_candidate_only')
            if REFERENCE_BASIS_FIELD in h:
                rows[-1]['reference_model'] = 'assume_flat_after_percent_single_observed_stack'
                rows[-1]['reference_attack_flat'] = flat_attack
                rows[-1]['reference_defense_flat'] = b.get('defense_flat', Decimal(0))
            if 'source_skill_id' in selection:
                rows[-1]['replacement_reference'] = dict(selection)
            if key is not None:
                rows[-1]['key_receipt'] = key
                rows[-1]['key_adjusted_base_defense'] = defense * (1 - key['defense_ignore_percent']/100)
            if equipment is not None:
                rows[-1]['equipment_receipt'] = equipment
                rows[-1]['combined_adjusted_base_defense'] = before_defense
            if ally_key is not None:
                rows[-1]['ally_key_receipt'] = ally_key
                rows[-1]['combined_adjusted_base_defense'] = before_defense
            if phenomenon is not None:
                rows[-1]['phenomenon_receipt'] = phenomenon
                rows[-1]['combined_adjusted_base_defense'] = before_defense
            if receipt is not None:
                rows[-1]['mechanic_receipt'] = receipt['provenance']
            critical_probabilities.append({side: values['critical_probability_used']
                                           for side, values in (('before', before), ('after', after))})
            rows[-1]['critical_probability'] = critical_probabilities[-1].copy()
            if receipt is not None and 'conditional_critical' in receipt:
                chain = receipt['conditional_critical']
                probabilities = critical_probabilities[chain['first_index']]
                branches = {}
                for side, base, target_defense, effect in (
                        ('before', before, before_defense, manual), ('after', after, effective_defense, effects)):
                    boosted_effect = dict(effect)
                    for ch, amount in chain['effects'].items():
                        boosted_effect[ch] += amount
                    boosted = price_hit(panel, dict(common, target_defense=target_defense), boosted_effect,
                                   flat_attack=flat_attack if side == 'after' else Decimal(0))
                    p = probabilities[side]
                    expected = (1-p)*base['expected_damage'] + p*boosted['expected_damage']
                    branches[side] = dict(first_critical_probability=p,
                                          if_first_normal={k:base[k] for k in keep},
                                          if_first_critical={k:boosted[k] for k in keep},
                                          if_first_normal_probability=base['critical_probability_used'],
                                          if_first_critical_probability=boosted['critical_probability_used'],
                                          expected_damage=expected)
                    # A branch mixture has no single normal/critical hit value.
                    rows[-1][side] = dict(normal_hit=None, critical_hit=None, expected_damage=expected)
                rows[-1]['conditional_critical_branches'] = branches
                if ice_proof is not None:
                    projection = rows[-1]['alva_ally_ice_projection']
                    boosted_effect = dict(projected_effects)
                    for ch, amount in chain['effects'].items():
                        boosted_effect[ch] += amount
                    boosted = price_hit(panel, dict(common, target_defense=effective_defense, skill_multiplier=adjusted_multiplier),
                                   boosted_effect, flat_attack=flat_attack)
                    p = probabilities['after']
                    # Alva's allied effects cannot change the first critical rate.
                    expected = (1-p)*candidate['expected_damage'] + p*boosted['expected_damage']
                    projection.update(before=dict(rows[-1]['after']),
                        after=dict(normal_hit=None, critical_hit=None, expected_damage=expected),
                        conditional_critical_branches=dict(before=branches['after'], after=dict(
                            first_critical_probability=p,
                            if_first_normal={k:candidate[k] for k in keep},
                            if_first_critical={k:boosted[k] for k in keep},
                            if_first_normal_probability=candidate['critical_probability_used'],
                            if_first_critical_probability=boosted['critical_probability_used'],
                            expected_damage=expected)), critical_probability_used=None)
            maki = (makiatto_direct_proofs or {}).get(hit_index)
            if maki is not None:
                from .sentinel_makiatto import DIRECT_EFFECT_IDS, PASSIVE_TARGET_IDS, ICE_MARK_IDS
                active_ids = {b['buff_id'] for uid in (attacker,target) for b in snapshot.get(uid,{}).get('active_buffs',[])}
                if key is not None:
                    active_ids.update(r['buff_id'] for r in key['key_effects']['effects'] if r['active'] and r['included_in_hit'])
                if ally_key is not None:
                    active_ids.update(r['buff_id'] for r in ally_key['receipts'])
                if (active_ids & DIRECT_EFFECT_IDS or (maki['passive_target_effect'] is not None and active_ids & PASSIVE_TARGET_IDS)
                        or (maki.get('ice_mark_effect') is not None and active_ids & ICE_MARK_IDS)
                        or effects['fixed_damage'] != 0):
                    raise ValueError('마키아토 직접 효과 중복 버프 또는 고정 피해 비교 미지원')
                extra_ignore = Decimal(maki['defense_ignore_permille'])/10
                if ignore + extra_ignore > 100:
                    raise ValueError('각인 포함 방어 무시 합계 100% 초과')
                projected_defense = (defense*(1+b.get('defense_percent',Decimal(0))/100)+b.get('defense_flat',Decimal(0)))*(1-(ignore+extra_ignore)/100)
                projected_effects = dict(effects)
                for field, channel in (('attack_bonus_permille','attack_buff_percent'), ('crit_rate_bonus_permille','crit_rate_bonus_pp'),
                                       ('crit_damage_bonus_permille','crit_damage_bonus_pp'), ('damage_bonus_permille','damage_bonus_percent')):
                    projected_effects[channel] += Decimal(maki[field])/10
                if ice_proof is not None:
                    projected_effects['damage_bonus_percent'] += Decimal(ice_proof['damage_bonus_permille'])/10
                    projected_effects['crit_damage_bonus_pp'] += Decimal(ice_proof['crit_damage_bonus_permille'])/10
                projected_common = dict(common, target_defense=projected_defense, skill_multiplier=adjusted_multiplier)
                candidate = price_hit(panel, projected_common, projected_effects, flat_attack=flat_attack)
                projection = dict(maki, before=dict(rows[-1]['after']), after={k:candidate[k] for k in keep},
                    projected_effects=projected_effects, projected_target_defense=projected_defense,
                    alva_effect_included=ice_proof is not None, critical_probability_used=candidate['critical_probability_used'])
                if receipt is not None and 'conditional_critical' in receipt:
                    first_projection = rows[chain['first_index']]['makiatto_direct_projection']
                    p = first_projection['critical_probability_used']
                    boosted_effect = dict(projected_effects)
                    for ch, amount in chain['effects'].items():
                        boosted_effect[ch] += amount
                    boosted = price_hit(panel, projected_common, boosted_effect, flat_attack=flat_attack)
                    expected = (1-p)*candidate['expected_damage']+p*boosted['expected_damage']
                    projection.update(after=dict(normal_hit=None, critical_hit=None, expected_damage=expected),
                        conditional_critical_branches=dict(before=branches['after'], after=dict(
                            first_critical_probability=p, if_first_normal={k:candidate[k] for k in keep},
                            if_first_critical={k:boosted[k] for k in keep},
                            if_first_normal_probability=candidate['critical_probability_used'],
                            if_first_critical_probability=boosted['critical_probability_used'], expected_damage=expected)),
                        critical_probability_used=None)
                rows[-1]['makiatto_direct_projection'] = projection
        totals = {side:sum((r[side]['expected_damage'] for r in rows), Decimal(0)) for side in ('before','after')}
        return dict(revision=revision, model=model, model_status='community_research_only',
                    hits=rows, expected_total=totals, difference=totals['after']-totals['before'],
                    scope='Partial display-matched active scalar subset only; input attack scaling and additive incoming/outgoing/defense treatment are assumptions. Other effects exclude selected skill bonus and these buff scalars. No automatic targeting, damage element, cast, stack, full skill, panel write, or optimizer scoring.')
