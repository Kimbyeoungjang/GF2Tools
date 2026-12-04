"""Attack-local buff receipts, separate from durable buff lifetime observations.

Only reviewed source IDs are accepted. A snapshot declares the complete set
of reviewed local buffs for one recorded hit, not the entire game buff list.
No candidate or observed scalar is applied to damage.
"""
from .receipts import _int, _shape

# cap, raw duration (None = no finite bound), scalar, permille/stack
RULES = {
    102108013: (3, 1, 'hit_damage', 100),
    102108023: (3, 1, 'hit_damage', 100),
    102108033: (3, 1, 'hit_damage', 100),
    10210401: (3, 1, 'hit_damage', 50),
    10210402: (5, 1, 'hit_damage', 50),
    102109082: (5, 1, 'hit_damage', 50),
    102109071: (1, 1, 'hit_damage', 70),
    10520801: (8, None, 'element_add_poison', 50),
    10520802: (12, None, 'element_add_poison', 50),
    105204111: (1, 1, 'hit_damage', 200),
    105204131: (1, 1, 'hit_damage', 400),
    10520402: (5, 1, 'hit_damage', 100),
    105209021: (1, 1, 'hit_damage', 300),
    105209072: (1, 1, 'hit_damage', 100),
}


def _candidates(hit, rank, keys, chain, casts):
    sid = hit['skill_id']
    if hit['event'] in ('direct_attack', 'basic_attack', 'precision_primary', 'precision_secondary'):
        row = chain[hit['occurrence']]
        expected = {10520801 if rank < 2 else 10520802: row['detail']['zeal_before']}
        if sid in (10520411, 10520412, 10520413):
            expected[105204131 if rank == 6 else 105204111] = 1
        cast = casts.get(hit['occurrence'])
        if cast is not None:
            if rank >= 3:
                bonus = cast['hit_count_bonus_percent']
                expected[10520402] = None if bonus is None else bonus // 10
            if 205202 in keys:
                bonus = cast['single_target_key_bonus_percent']
                expected[105209021] = None if bonus is None else bonus // 30
            if 901052 in keys:
                expected[105209072] = cast['nominal_imprint_bonus_percent'] // 10
        elif 901052 in keys and hit['event'] != 'basic_attack':
            # Non-drift imprint receipts do not yet prove the actual hit link.
            expected[105209072] = None
        return expected
    p = hit.get('peritya_candidate')
    if p is None:
        return None
    support = hit['klukai_ally_conditions']['attack_kind'] == 'support'
    expected = {}
    if support:
        bid = 102108013 if rank < 5 else 102108023 if rank < 6 else 102108033
        expected[bid] = None if sid == 102109081 else p['movement_damage_percent'] // 10
    if sid in (10210401, 10210402, 10210403):
        bonus = p['ultimate_target_damage_percent']
        expected[10210401 if sid == 10210401 else 10210402] = None if bonus is None else bonus // 5
    if p['leap'] and hit['klukai_ally_conditions']['element'] == 'acid':
        target = next(t for t in p['target_effects'] if t['target_id'] == hit['target_id'])
        expected[102109082] = target['acid_debuff_damage_percent'] // 5
    if p['imprint'] and not support:
        expected[102109071] = p['imprint_damage_percent'] // 7 if hit['klukai_ally_conditions']['hit_list_complete'] else None
    return expected


def attach_attack_buffs(observations, hits, roster, keys, chain, result, checkpoints):
    if type(observations) is not list or len(observations) > 4096:
        raise ValueError('타격별 버프 관측 목록 0~4096개 필요')
    chain_rows = {r['occurrence']: r for r in chain['events']}
    cast_rows = {r['occurrence']: r['detail'] for r in result['events'] if r['event'] == 'drift_cast'}
    casts = {r['attack_occurrence']: cast_rows[r['cast_occurrence']] for r in result['linked_drift_direct_attacks']}
    points = {p['occurrence']: p for p in checkpoints}
    eligible = {}
    for h in hits:
        rank = roster[h['unit_id']]['rank']
        expected = _candidates(h, rank, keys, chain_rows, casts)
        if expected is not None:
            eligible[h['occurrence'], h['hit_index']] = (h, expected)
    seen = set()
    for row in observations:
        _shape(row, ('occurrence', 'hit_index', 'isolated_observed', 'buffs'))
        key = (_int(row['occurrence'], 1, 1000000, '타격 발생 번호'), _int(row['hit_index'], 1, 128, '타격 순번'))
        if key not in eligible or key in seen or row['isolated_observed'] is not True:
            raise ValueError('고유 타격별 버프 명시 관측 필요')
        seen.add(key)
        h, expected = eligible[key]
        items = row['buffs']
        if type(items) is not list or len(items) > len(expected):
            raise ValueError('검토된 타격 버프 목록 필요')
        observed = {}
        for b in items:
            _shape(b, ('buff_id', 'stacks'))
            bid = _int(b['buff_id'], 1, 10**10, '타격 버프 ID')
            if bid not in expected or bid in observed:
                raise ValueError('타격 버프 출처/돌파/대상 오류')
            observed[bid] = _int(b['stacks'], 1, RULES[bid][0], '타격 버프 스택')
        comparisons = []
        for bid, nominal in sorted(expected.items()):
            _, _, scalar, permille = RULES[bid]
            actual = observed.get(bid, 0)
            comparisons.append(dict(buff_id=bid, scalar=scalar, nominal_stacks=nominal, observed_stacks=actual,
                                    nominal_permille=None if nominal is None else nominal * permille,
                                    observed_permille=actual * permille,
                                    stack_error=None if nominal is None else actual - nominal))
        h['acid_attack_buffs'] = dict(comparisons=comparisons,
            received_buff_context=[b for b in points[h['pre_event_context_occurrence']]['active_buffs'] if b['recipient_id'] == h['unit_id']],
            damage_application_confirmed=False, full_buff_state_confirmed=False)
    missing = [dict(occurrence=n, hit_index=i) for n, i in sorted(eligible.keys() - seen)]
    # Peritya without a config cannot establish rank/key/target candidates.
    unconfigured = [dict(occurrence=h['occurrence'], hit_index=h['hit_index']) for h in hits
                    if roster[h['unit_id']]['doll_id'] == 1021 and 'peritya_candidate' not in h]
    return dict(eligible_hit_count=len(eligible), observed_hit_count=len(seen), missing_hits=missing,
                unconfigured_peritya_hits=unconfigured, incomplete=bool(missing or unconfigured),
                automatic_buff_lifetime=False, damage_application_confirmed=False)
