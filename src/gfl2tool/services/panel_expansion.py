"""Optional conservative expansion of verified panel plans, not combat DPS.

Default: detached parts with unchanged set summary and empty same-model
weapons. Explicit local planning modes may use observed empty key positions
and compare other weapons/sets by direct panel stats only, not combat effects.
"""
from copy import deepcopy
from decimal import Decimal
from gf2_account_import import weapon_property_catalog as wp
from gf2_account_import.reference_data import use_snapshot
from .panel_part_baseline import _prepare_panel_inputs, panel_key_payload, rebase_common_keys
from .part_exchange import part_vector
from .equipment_planner import _int
from .part_allocation import expected_crit_index
from .formation_attachment_optimizer import AssignmentCancelled
from .tactic_equipment import ImportedEquipmentStore
from .account_reference import index, instance_key_properties
from .key_allocation import key_owner_compatible

ZERO = Decimal(0)
FIELDS = ('fixed', 'bonus_percent', 'crit_rate', 'crit_damage')


def weapon_vector(row):
    """Use the same approved static growth rule as the panel ledger."""
    try:
        model, level = int(row['item_id']), int(row['level'])
        refs = wp.base_properties(model)
        scale = wp.panel_level_reference(level)
        if (not refs or scale is None or row['level_reference_status'] != 'within_observed_positive_range'
                or not wp.direct_panel_rank_known(row) or not 1 <= level <= wp.limits()[model][0]):
            return None
        values = {x.field_code: x.value_units for x in refs}
        return (Decimal(wp.panel_flat_value(values.get(2, 0), scale[0])),
                *(Decimal(values.get(c, 0))/10 for c in (29, 9, 10)))
    except (KeyError, ValueError, TypeError):
        return None


def allowed_weapon(engine, old_uid, uid, *, static_only=False, linked_weapon_uids=None):
    old, new = engine.weapons.get(old_uid, {}), engine.weapons.get(uid, {})
    if (not old or not new or uid == old_uid or old.get('owner_reference_status') != 'verified'
            or new.get('owner_reference_status') != 'no_link_observed'
            or new.get('equipped_doll_id') not in ('', '0', 0, None)
            or (not static_only and old.get('item_id') != new.get('item_id'))
            or (uid in linked_weapon_uids if linked_weapon_uids is not None else
                (any(str(r.get('weapon_uid')) == uid for r in engine.dolls.values())
                 or any(str(r.get('weapon_uid')) == uid for r in engine.parts.values())))
            or any(r.get('attachment_uid') not in ('', '0', 0, None) for r in engine.weapon_slots.get(uid, []))):
        return False
    # Conservative mode retains the skill rank. Static comparison explicitly
    # excludes weapon skill effects, but still requires an observed rank.
    return (old.get('rank') not in ('', None) and new.get('rank') not in ('', None)
            and (static_only or old.get('rank') == new.get('rank'))
            and old.get('rank_reference_status') == new.get('rank_reference_status') == 'within_observed_positive_range')



def _owned_weapon_pool(engine, baseline, scores, contexts):
    """Only scored members with complete original weapon and part links."""
    pool = set()
    for pos, row in baseline.items():
        if pos not in scores or not row['weapon'] or None in row['parts'].values():
            continue
        uid, did = row['weapon'], str(engine.members[pos])
        weapon = engine.weapons.get(uid, {})
        ctx = contexts.get(int(did), {})
        if (weapon.get('owner_reference_status') != 'verified'
                or weapon.get('rank_reference_status') != 'within_observed_positive_range'
                or weapon.get('rank') in ('', None)
                or str(weapon.get('equipped_doll_id')) != did
                or str(engine.dolls.get(did, {}).get('weapon_uid')) != uid
                or {str(d) for d, r in engine.dolls.items() if str(r.get('weapon_uid')) == uid} != {did}):
            continue
        linked = {str(u) for u, r in engine.parts.items() if str(r.get('weapon_uid')) == uid}
        observed = {str(r['attachment_uid']) for r in engine.weapon_slots.get(uid, [])
                    if r.get('attachment_uid') not in ('', '0', 0, None)}
        if linked != set(_uids(row)) or observed != linked:
            continue
        v = weapon_vector(weapon)
        if v is not None and v == ctx.get('weapon_vector'):
            pool.add(uid)
    return pool


def _weapon_assignment(choices, incumbent, check):
    """Exact lexicographic matching with individual incumbent score floors.

    Keep all equal-score edges until later members have been optimized. An
    augmenting-path feasibility test avoids enumerating permutations of UIDs.
    """
    if not choices:
        return dict(incumbent)
    positions = list(choices)
    edges = {p: sorted(choices[p], key=lambda u: (-choices[p][u], u != incumbent[p], u)) for p in positions}

    def matching():
        owner = {}

        def augment(pos, seen):
            check()
            for uid in edges[pos]:
                if uid in seen:
                    continue
                seen.add(uid)
                if uid not in owner or augment(owner[uid], seen):
                    owner[uid] = pos
                    return True
            return False

        for pos in positions:
            if not augment(pos, set()):
                return None
        return {p:u for u,p in owner.items()}

    for pos in positions:
        original = edges[pos]
        values = sorted({choices[pos][u] for u in original})
        # Feasibility is monotone in the lower score threshold. Binary search
        # avoids matching once per distinct weapon value in large inventories.
        lo, hi = 0, len(values)
        while lo + 1 < hi:
            check()
            mid = (lo+hi)//2
            edges[pos] = [u for u in original if choices[pos][u] >= values[mid]]
            if matching() is not None:
                lo = mid
            else:
                hi = mid
        edges[pos] = [u for u in original if choices[pos][u] == values[lo]]
        if matching() is None:
            raise ValueError('무기 공동 배분 가능 조합 없음')
    result = matching()
    if result is None:
        raise ValueError('무기 공동 배분 오류')
    if all(choices[p][result[p]] == choices[p][incumbent[p]] for p in positions):
        return dict(incumbent)
    return result


def _joint_weapons(engine, baseline, final, scores, order, contexts, keys, kp, vectors, check):
    """Optimize weapons with the recommended keys/parts fixed, panel stats only."""
    pool = _owned_weapon_pool(engine, baseline, scores, contexts)
    reserved = {row['weapon'] for p,row in final.items() if p not in scores}
    choices, incumbent = {}, {}
    trials = 0
    for pos in order:
        check()
        if pos not in scores:
            continue
        base, row = baseline[pos], final[pos]
        did = int(engine.members[pos])
        ctx = contexts[did]
        previous = weapon_vector(engine.weapons[base['weapon']])
        active = weapon_vector(engine.weapons[row['weapon']])
        if previous is None or active is None or previous != ctx.get('weapon_vector'):
            continue
        updated = rebase_common_keys(ctx, [u for u in base['keys'] if u], [u for u in row['keys'] if u],
                                     keys, kp, allow_additions=True)
        before, after = (_sum_vectors(_uids(r), vectors) for r in (base,row))
        if updated is None or before is None or after is None:
            continue
        delta = tuple(b-a for a,b in zip(before,after))
        t = updated['calculated_panel']
        if _score(t, tuple(d+b-a for d,a,b in zip(delta,previous,active))) != scores[pos][1]:
            raise ValueError('무기 공동 배분 기준 점수 불일치')
        incumbent[pos] = row['weapon']
        choices[pos] = {row['weapon']:scores[pos][1]}
        for uid in sorted(engine.choices(str(did), 'weapon')):
            check()
            if uid in reserved or uid == row['weapon']:
                continue
            if uid not in pool and not allowed_weapon(engine, base['weapon'], uid, static_only=True):
                continue
            v = weapon_vector(engine.weapons[uid])
            if v is None:
                continue
            value = _score(t, tuple(d+b-a for d,a,b in zip(delta,previous,v)))
            trials += 1
            if value is not None and value >= scores[pos][1]:
                choices[pos][uid] = value
    # A scored member can still be excluded because its weapon growth is
    # unresolved. Its current weapon must not be reassigned either.
    reserved = {row['weapon'] for p,row in final.items() if p not in choices}
    choices = {p:{u:v for u,v in options.items() if u not in reserved} for p,options in choices.items()}
    assignment = _weapon_assignment(choices, incumbent, check)
    changes = 0
    for pos, uid in assignment.items():
        if uid != final[pos]['weapon']:
            changes += 1
        final[pos]['weapon'] = uid
        scores[pos] = (scores[pos][0], choices[pos][uid])
    return changes, trials, len(choices)

def detached_key_vector(uid, row, refs, engine, did):
    """Only physical detached ordinary keys with known direct properties."""
    model = row.get('key_id')
    if (str(row.get('key_type')) != '2' or type(model) is not int
            or (911000 <= model <= 911999 and model != 910000 + int(did))
            or engine.key_claims.get(uid, 0) or not key_owner_compatible(
                {'owner_link': engine.key_owners.get(uid)}, None, allow_absent_detached=True)
            or not key_owner_compatible(row, None, allow_absent_detached=True)):
        return None
    props = instance_key_properties(refs.get(model), row)
    if props is None or any(props[k] != 0 for k in ('2', '3', '5')) or any(props[k] is None for k in ('29', '9', '10')):
        return None
    return (ZERO, props['29'], props['9'], props['10'])


def allowed_set_change(engine, baseline, row, *, static_only=False):
    old, new = engine.set_summary(baseline), engine.set_summary(row)
    return old == new or (static_only and old[1] == new[1] == 0)


def _uids(row):
    return tuple(u for u in row['parts'].values() if u)


def _sum_vectors(ids, vectors):
    if any(u not in vectors for u in ids):
        return None
    return tuple(sum((vectors[u][i] for u in ids), ZERO) for i in range(4))


def _panel_stats(t, delta):
    fixed, bonus, crit, damage = (t[k]+v for k,v in zip(FIELDS, delta))
    if min(fixed, bonus, crit, t['emblem']) < 0 or damage < 100:
        return None
    return {'attack':fixed*(1+bonus/100)+t['emblem'], 'crit_rate':crit, 'crit_damage':damage}


def _score(t, delta):
    stats = _panel_stats(t, delta)
    return expected_crit_index(**stats) if stats is not None else None


def _fill_observed_keys(engine, did, base, row, keys, refs, used_keys, t, delta, current, check):
    trials = 0
    for slot in sorted(engine.observed_empty_key_slots(did)):
        if base['keys'][slot] or row['keys'][slot]:
            continue
        best_uid, best_value, best_delta = None, current, delta
        for uid in sorted(engine.choices(str(did), 'keys')):
            check()
            if uid in used_keys or uid not in keys:
                continue
            v = detached_key_vector(uid, keys[uid], refs, engine, did)
            if v is None:
                continue
            trial = tuple(d+x for d,x in zip(delta,v))
            value = _score(t, trial)
            trials += 1
            if value is not None and value > best_value:
                best_uid, best_value, best_delta = uid, value, trial
        if best_uid is not None:
            row['keys'][slot] = best_uid
            used_keys.add(best_uid)
            current, delta = best_value, best_delta
    return current, delta, trials


def expand_key_only_plan(engine, baseline, incumbent, scores, positions, contexts, keys, payload, *, should_cancel=None, progress=None):
    """Fill evidenced empty key positions only, after occupied-key assignment.

    No part, weapon or remolding changes. Slot unlock is not established.
    """
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')
    check()
    if payload.get('capture_complete_key_owners') is not True:
        raise ValueError('공용키 전체 소유권 검증 필요')
    refs = index(payload, 'common_key_properties')
    final, scores = deepcopy(incumbent), dict(scores)
    used = {u for r in final.values() for u in r['keys'] if u}
    info = {'filled_keys': 0, 'scored_added': 0, 'trials': 0, 'complete': False}
    for n, pos in enumerate(positions, 1):
        check()
        if progress:
            progress(f'빈 공용키 계획 {n}/{len(positions)}')
        did = int(engine.members[pos])
        old, row = baseline[pos], final[pos]
        if old['weapon'] != row['weapon'] or old['parts'] != row['parts']:
            raise ValueError('공용키 단독 추천의 다른 장비 변경 오류')
        ctx = contexts.get(did)
        if not ctx or not all(k in ctx['calculated_panel'] for k in (*FIELDS, 'attack', 'emblem')):
            continue
        a, b = ([u for u in r['keys'] if u] for r in (old,row))
        updated = rebase_common_keys(ctx, a, b, keys, payload)
        if updated is None or not all(k in updated['calculated_panel'] for k in FIELDS):
            continue
        initial, current = (_score(c['calculated_panel'], (ZERO,)*4) for c in (ctx,updated))
        if initial is None or current is None or current < initial:
            continue
        if pos in scores:
            if scores[pos] != (initial,current):
                raise ValueError('공용키 전체 능력치 점수 불일치')
        elif row != old:
            continue
        current, _, trials = _fill_observed_keys(engine, did, old, row, keys, refs, used,
            updated['calculated_panel'], (ZERO,)*4, current, check)
        info['trials'] += trials
        replay = rebase_common_keys(ctx, a, [u for u in row['keys'] if u], keys, payload, allow_additions=True)
        if replay is None or _score(replay['calculated_panel'], (ZERO,)*4) != current:
            raise ValueError('빈 공용키 점수 재생 불일치')
        if pos not in scores:
            info['scored_added'] += 1
        scores[pos] = (initial,current)
    check()
    info['filled_keys'] = sum(not old and bool(new) for p, row in incumbent.items()
                              for old, new in zip(row['keys'], final[p]['keys']))
    return engine.validate(final), scores, info


def expand_panel_plan(repo, engine, baseline, incumbent, scores, order, *, fill_empty_keys=False, static_only=False, should_cancel=None, progress=None):
    """Lexicographic local improvement; exact score replay.

    Default preserves keys, occupied parts and sets. Explicit planning flags
    extend that scope without certifying slot unlock or combat effects.
    """
    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    def emit(message):
        check()
        if progress:
            progress(message)

    emit('확장 장비 검증')
    imported = ImportedEquipmentStore(repo).load()
    levels = {int(r['doll_id']): int(r['level']) for r in repo.rows('dolls')}
    ordered = [(int(engine.members[p]), levels[int(engine.members[p])]) for p in order if int(engine.members[p]) in levels]
    payload, contexts, snapshot = _prepare_panel_inputs(repo, imported, ordered, weapon_terms=True)
    info = {'weapons': 0, 'filled_parts': 0, 'filled_keys': 0, 'replaced_parts': 0,
            'scored_added': 0, 'trials': 0, 'complete': False,
            'fill_empty_keys': fill_empty_keys, 'static_only': static_only,
            'joint_weapon_changes': 0, 'joint_weapon_trials': 0, 'joint_weapon_members': 0}
    if not (payload.get('capture_complete_part_owners') and payload.get('capture_complete_key_owners')):
        return incumbent, scores, info
    kp = panel_key_payload(payload, snapshot)
    parts = imported['attachments_by_uid']
    keys = imported['common_keys_by_uid']
    key_refs = index(kp, 'common_key_properties')
    vectors = {uid:v for uid,row in parts.items() if (v := part_vector(row)) is not None}
    available = {uid for uid,row in parts.items() if uid in vectors and row.get('weapon_uid') == 0
                 and row.get('state_raw') in (0, 1)}
    final, scores = deepcopy(incumbent), dict(scores)
    used_parts = {u for r in final.values() for u in _uids(r)}
    used_weapons = {r['weapon'] for r in final.values() if r['weapon']}
    used_keys = {u for r in final.values() for u in r['keys'] if u}
    weapon_cache = {}
    with use_snapshot(snapshot):
        # Reserve the complete conservative result before wider candidates can
        # consume its spare inventory. Every subsequent change improves that
        # member's current score without taking gear from any other member.
        passes = [(False, False)]
        if fill_empty_keys or static_only:
            passes.append((fill_empty_keys, static_only))
        for add_keys, wide in passes:
            for idx,pos in enumerate(order, 1):
                emit(f'{"추가 탐색" if wide or add_keys else "기본 확장"} {idx}/{len(order)}')
                did = int(engine.members[pos])
                base, row = baseline[pos], final[pos]
                ctx = contexts.get(did)
                if not ctx or not base['weapon'] or None in base['parts'].values():
                    continue
                t0 = ctx['calculated_panel']
                if not all(k in t0 for k in (*FIELDS, 'attack', 'emblem')):
                    continue
                old_keys, new_keys = ([u for u in r['keys'] if u] for r in (base,row))
                updated = rebase_common_keys(ctx, old_keys, new_keys, keys, kp)
                if updated is None or not all(k in updated['calculated_panel'] for k in FIELDS):
                    continue
                t = updated['calculated_panel']
                old_parts, new_parts = (_sum_vectors(_uids(r), vectors) for r in (base,row))
                if old_parts is None or new_parts is None:
                    continue
                delta = tuple(b-a for a,b in zip(old_parts,new_parts))
                old_weapon = weapon_vector(engine.weapons[base['weapon']])
                active_weapon = old_weapon
                if row['weapon'] != base['weapon']:
                    active_weapon = weapon_vector(engine.weapons[row['weapon']])
                    if old_weapon is None or active_weapon is None or old_weapon != ctx.get('weapon_vector'):
                        raise ValueError('확장 추천 무기 수치 오류')
                    delta = tuple(d+b-a for d,a,b in zip(delta,old_weapon,active_weapon))
                initial = _score(t0, (ZERO,)*4)
                current = _score(t, delta)
                if initial is None or current is None or current < initial:
                    continue
                if pos in scores:
                    if scores[pos] != (initial,current):
                        raise ValueError('확장 추천 기준 점수 불일치')
                elif row != base:
                    continue
                # A different level of the same model has the same verified direct
                # properties except its scaled flat attack. Rank is kept identical.
                if (not add_keys or wide) and old_weapon is not None and old_weapon == ctx.get('weapon_vector'):
                    best_uid, best_value, best_delta = row['weapon'], current, delta
                    for uid in sorted(engine.choices(str(did), 'weapon')):
                        check()
                        if uid in used_weapons or not allowed_weapon(engine, base['weapon'], uid, static_only=wide):
                            continue
                        if uid not in weapon_cache:
                            weapon_cache[uid] = weapon_vector(engine.weapons[uid])
                        v = weapon_cache[uid]
                        if v is None:
                            continue
                        trial = tuple(d+b-a for d,a,b in zip(delta,active_weapon,v))
                        value = _score(t, trial)
                        info['trials'] += 1
                        if value is not None and value > best_value:
                            best_uid, best_value, best_delta = uid, value, trial
                    if best_uid != row['weapon']:
                        used_weapons.remove(row['weapon'])
                        used_weapons.add(best_uid)
                        row['weapon'], current, delta = best_uid, best_value, best_delta
                # Recheck the entire set summary for every actual addition; never
                # count an unknown slot as empty or a new combat set as panel gain.
                for slot, old in base['parts'].items():
                    installed = row['parts'][slot]
                    if old is None or installed is None or (installed and not wide) or (add_keys and not wide):
                        continue
                    if installed and installed not in vectors:
                        continue
                    removed = vectors[installed] if installed else (ZERO,)*4
                    best_uid, best_value, best_delta = installed, current, delta
                    for uid in sorted(engine.choices(str(did), 'parts', slot)):
                        check()
                        if uid not in available or uid in used_parts:
                            continue
                        candidate = {**row, 'parts': {**row['parts'], slot:uid}}
                        if not allowed_set_change(engine, base, candidate, static_only=wide):
                            continue
                        trial = tuple(d+v-a for d,v,a in zip(delta,vectors[uid],removed))
                        value = _score(t, trial)
                        info['trials'] += 1
                        if value is not None and value > best_value:
                            best_uid, best_value, best_delta = uid, value, trial
                    if best_uid != installed:
                        row['parts'][slot] = best_uid
                        if installed:
                            used_parts.remove(installed)
                        used_parts.add(best_uid)
                        current, delta = best_value, best_delta
                if add_keys:
                    current, delta, trials = _fill_observed_keys(engine, did, base, row, keys, key_refs,
                        used_keys, t, delta, current, check)
                    info['trials'] += trials
                if pos not in scores:
                    info['scored_added'] += 1
                scores[pos] = (initial,current)
        if static_only:
            emit('무기 공동 배분')
            changes, trials, members = _joint_weapons(engine, baseline, final, scores, order, contexts, keys, kp, vectors, check)
            info.update(joint_weapon_changes=changes, joint_weapon_trials=trials, joint_weapon_members=members)
            info['trials'] += trials
    check()
    info['weapons'] = sum(final[p]['weapon'] != incumbent[p]['weapon'] for p in final)
    info['filled_parts'] = sum(not old and final[p]['parts'][slot] not in ('', None)
                               for p, row in incumbent.items() for slot, old in row['parts'].items())
    info['replaced_parts'] = sum(bool(old) and final[p]['parts'][slot] != old
                                 for p, row in incumbent.items() for slot, old in row['parts'].items())
    info['filled_keys'] = sum(not old and new not in ('', None) for p, row in incumbent.items()
                              for old, new in zip(row['keys'], final[p]['keys']))
    return engine.validate(final), scores, info


def audit_expanded_plan(repo, engine, baseline, final, scores, info, *, panel_details=None, remolding_details=None, should_cancel=None):
    """Recheck expansion scope and exact scores against the original capture.

    Also used before local save, independently of the optimizer's delta cache.
    """
    details = {}
    traits = {}
    fill_keys, static_only = info.get('fill_empty_keys', False), info.get('static_only', False)
    if type(fill_keys) is not bool or type(static_only) is not bool:
        raise ValueError('확장 추천 옵션 오류')
    imported = ImportedEquipmentStore(repo).load()
    levels = {int(r['doll_id']): int(r['level']) for r in repo.rows('dolls')}
    ordered = [(int(did), levels[int(did)]) for did in engine.members.values() if int(did) in levels]
    payload, contexts, snapshot = _prepare_panel_inputs(repo, imported, ordered, weapon_terms=True)
    if not (payload.get('capture_complete_part_owners') and payload.get('capture_complete_key_owners')):
        raise ValueError('확장 추천 소유권 불완전')
    kp = panel_key_payload(payload, snapshot)
    refs = index(kp, 'common_key_properties')
    keys = imported['common_keys_by_uid']
    parts = imported['attachments_by_uid']
    vectors = {uid:v for uid,row in parts.items() if (v := part_vector(row)) is not None}
    if set(scores) - set(baseline):
        raise ValueError('확장 추천 점수 대상 오류')
    original_parts = {u for row in baseline.values() for u in _uids(row)}
    original_keys = {u for row in baseline.values() for u in row['keys'] if u}
    with use_snapshot(snapshot):
        owned_weapons = _owned_weapon_pool(engine, baseline, scores, contexts) if static_only else set()
        engine.validate(final)
        for pos, old in baseline.items():
            if should_cancel and should_cancel():
                raise AssignmentCancelled('계산 취소')
            row = final[pos]
            did = int(engine.members[pos])
            if pos not in scores and row != old:
                raise ValueError('미평가 인형 장비 변경 오류')
            if not allowed_set_change(engine, old, row, static_only=static_only):
                raise ValueError('추천 세트 변경 오류')
            for slot, original in old['parts'].items():
                new = row['parts'][slot]
                if (original is None and new is not None) or (original and not new):
                    raise ValueError('미수집 또는 장착 부착물 슬롯 변경 오류')
                if new and new != original:
                    candidate = parts.get(new, {})
                    if candidate.get('state_raw') not in (0, 1) or new not in vectors:
                        raise ValueError('추천 부착물 상태 또는 수치 오류')
                    detached = candidate.get('weapon_uid') == 0
                    if not detached and new not in original_parts:
                        raise ValueError('추천 부착물 소유권 오류')
                    if not original and not detached:
                        raise ValueError('빈 슬롯 장비 소유권 오류')
                    if original:
                        previous = parts.get(original, {})
                        same_model_effect = all(_int(previous.get(k)) is not None and _int(previous.get(k)) == _int(candidate.get(k)) for k in ('part_id', 'effect_id'))
                        if not same_model_effect and not (static_only and detached):
                            raise ValueError('추천 부착물 모델 또는 세트 오류')
            for slot, (original, new) in enumerate(zip(old['keys'], row['keys'])):
                if original and not new:
                    raise ValueError('기존 공용키 슬롯 제거 오류')
                if new and new != original:
                    candidate = keys.get(new, {})
                    model = candidate.get('key_id')
                    if (str(candidate.get('key_type')) != '2' or type(model) is not int
                            or (911000 <= model <= 911999 and model != 910000 + did)
                            or (new not in original_keys and detached_key_vector(new, candidate, refs, engine, did) is None)):
                        raise ValueError('추천 공용키 장착 조건 또는 소유권 오류')
                if original != new and not original:
                    if (not fill_keys or not new or slot not in engine.observed_empty_key_slots(did)
                            or detached_key_vector(new, keys.get(new, {}), refs, engine, did) is None):
                        raise ValueError('빈 공용키 배치 근거 오류')
            if pos not in scores:
                continue
            ctx = contexts.get(did)
            if ctx is None or not all(k in ctx['calculated_panel'] for k in (*FIELDS, 'attack', 'emblem')):
                raise ValueError('확장 추천 계산 기준 없음')
            updated = rebase_common_keys(ctx, [u for u in old['keys'] if u], [u for u in row['keys'] if u],
                                         keys, kp, allow_additions=fill_keys)
            before_parts, after_parts = (_sum_vectors(_uids(r), vectors) for r in (old,row))
            if (updated is None or not all(k in updated['calculated_panel'] for k in FIELDS)
                    or before_parts is None or after_parts is None):
                raise ValueError('확장 추천 능력치 재생 실패')
            delta = tuple(b-a for a,b in zip(before_parts,after_parts))
            if old['weapon'] != row['weapon']:
                if row['weapon'] not in owned_weapons and not allowed_weapon(engine, old['weapon'], row['weapon'], static_only=static_only):
                    raise ValueError('추천 무기 변경 오류')
                previous, candidate = (weapon_vector(engine.weapons[r['weapon']]) for r in (old,row))
                if previous is None or candidate is None or previous != ctx.get('weapon_vector'):
                    raise ValueError('확장 추천 무기 수치 오류')
                delta = tuple(d+b-a for d,a,b in zip(delta,previous,candidate))
            initial = _score(ctx['calculated_panel'], (ZERO,)*4)
            current = _score(updated['calculated_panel'], delta)
            if initial is None or current is None or current < initial or scores[pos] != (initial,current):
                raise ValueError('확장 추천 기준 점수 불일치')
            details[pos] = {'before': _panel_stats(ctx['calculated_panel'], (ZERO,)*4),
                            'after': _panel_stats(updated['calculated_panel'], delta)}
            if 'current_remolding_levels' in ctx:
                traits[pos] = ctx['current_remolding_levels']
    if panel_details is not None:
        panel_details.update(details)
    if remolding_details is not None:
        remolding_details.update(traits)
    return True
