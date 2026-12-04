"""Derived display-matched scalar subset; cap is supported input scope, not a runtime guarantee."""
ACTIVE_SCALARS = {
    201103: ('공격 상승I', 1, 1, 1, 3, ((0, 'attack_percent', 100, 10),)),
    201202: ('공격 상승II', 1, 1, 1, 2, ((0, 'attack_percent', 150, 10),)),
    201203: ('공격 상승II', 1, 1, 1, 3, ((0, 'attack_percent', 150, 10),)),
    201302: ('공격 상승III', 1, 1, 1, 2, ((0, 'attack_percent', 200, 10),)),
    201303: ('공격 상승III', 1, 1, 1, 3, ((0, 'attack_percent', 200, 10),)),
    202202: ('방어 상승II', 1, 2, 1, 2, ((0, 'defense_percent', 300, 10),)),
    202203: ('방어 상승II', 1, 2, 1, 3, ((0, 'defense_percent', 300, 10),)),
    202302: ('방어 상승III', 1, 2, 1, 2, ((0, 'defense_percent', 400, 10),)),
    202303: ('방어 상승III', 1, 2, 1, 3, ((0, 'defense_percent', 400, 10),)),
    203202: ('이동 상승II', 1, 3, 1, 2, ((0, 'movement_tiles', 200, 100),)),
    203203: ('이동 상승II', 1, 3, 1, 3, ((0, 'movement_tiles', 200, 100),)),
    205101: ('피해 상승I', 1, 5, 1, 1, ((0, 'outgoing_damage_percent', 100, 10),)),
    212102: ('안정 공세I', 1, 12, 1, 2, ((0, 'outgoing_stability_points', 1, 1),)),
    212202: ('안정 공세II', 1, 12, 1, 2, ((0, 'outgoing_stability_points', 2, 1),)),
    220202: ('치명피해 상승II', 1, 20, 1, 2, ((0, 'critical_damage_pp', 200, 10),)),
    252202: ('방어 감소II', 1, 52, 1, 2, ((0, 'defense_percent', -300, 10),)),
    252203: ('방어 감소II', 1, 52, 1, 3, ((0, 'defense_percent', -300, 10),)),
    252303: ('방어 감소III', 1, 52, 1, 3, ((0, 'defense_percent', -400, 10),)),
    253201: ('이동 감소II', 1, 53, 1, 1, ((0, 'movement_tiles', -200, 100),)),
    253202: ('이동 감소II', 1, 53, 1, 2, ((0, 'movement_tiles', -200, 100),)),
    253302: ('이동 감소III', 1, 53, 1, 2, ((0, 'movement_tiles', -300, 100),)),
    261102: ('연약화I', 1, 61, 1, 2, ((0, 'incoming_damage_percent', 100, 10),)),
    261202: ('연약화II', 1, 61, 1, 2, ((0, 'incoming_damage_percent', 200, 10),)),
    265102: ('단일 방어I', 1, 65, 1, 2, ((0, 'incoming_single_damage_percent', -100, 10),)),
    265202: ('단일 방어II', 1, 65, 1, 2, ((0, 'incoming_single_damage_percent', -200, 10),)),
    310202: ('화끈한 공세II', 1, 1, 1, 2, ((0, 'attack_percent', 150, 10),)),
    310203: ('화끈한 공세II', 1, 1, 1, 3, ((0, 'attack_percent', 150, 10),)),
    331001: ('빙설 보루', 1, 0, 5, 18446744073709551615, ((0, 'incoming_damage_percent', -300, 10),)),
    340901: ('강산 부식II', 1, 52, 1, 1, ((0, 'defense_percent', -300, 10),)),
    341101: ('독소 고리', 1, 341100, 1, 1, ((0, 'incoming_acid_percent', -250, -10),)),
    10340701: ('통상 대책', 1, 0, 3, 18446744073709551615, ((0, 'incoming_area_damage_percent', -250, 10),)),
    10420401: ('요지부동', 1, 0, 1, 2, ((0, 'incoming_damage_percent', -200, 10), (1, 'incoming_stability_points', -2, 1))),
    10430501: ('열상', 8, 0, 8, 18446744073709551615, ((0, 'incoming_physical_percent', -300, -10),)),
    10520403: ('패닉', 1, 0, 1, 2, ((0, 'attack_percent', -300, 10), (1, 'outgoing_stability_points', -4, 1))),
    10530411: ('원금 보장', 1, 0, 1, 3, ((1, 'incoming_stability_points', -2, 1),)),
    10530412: ('원금 보장', 1, 0, 1, 3, ((1, 'incoming_stability_points', -2, 1),)),
    10530421: ('가격 협상', 1, 0, 1, 3, ((0, 'outgoing_damage_percent', 300, 10),)),
    10530422: ('가격 협상', 1, 0, 1, 3, ((0, 'outgoing_damage_percent', 600, 10),)),
    10530423: ('가격 협상', 1, 0, 1, 3, ((0, 'outgoing_damage_percent', 600, 10),)),
    10570701: ('찬란한 승화', 1, 0, 1, 2, ((1, 'outgoing_damage_percent', 300, 10),)),
    10570702: ('찬란한 승화', 1, 0, 1, 2, ((1, 'outgoing_damage_percent', 500, 10),)),
    10570703: ('찬란한 승화', 1, 0, 1, 4, ((1, 'outgoing_damage_percent', 500, 10),)),
    10610402: ('하중 구조', 1, 0, 1, 2, ((0, 'defense_percent', 300, 10), (1, 'incoming_stability_points', -2, 1))),
    10630501: ('추리 집념', 1, 0, 1, 3, ((0, 'incoming_damage_percent', -150, 10), (1, 'healing_percent', 150, 10))),
    10630502: ('추리 집념', 1, 0, 1, 3, ((0, 'incoming_damage_percent', -300, 10), (1, 'healing_percent', 300, 10), (2, 'outgoing_acid_percent', 300, 10))),
    10670502: ('감싸기', 1, 0, 1, 18446744073709551615, ((0, 'outgoing_ice_percent', 300, 10),)),
    10700501: ('수줍은 꽃받침', 1, 0, 1, 18446744073709551615, ((1, 'attack_percent', 500, 10), (2, 'critical_rate_pp', 200, 10))),
    10770401: ('흘러넘침', 1, 0, 1, 2, ((0, 'attack_percent', 200, 10),)),
    10770402: ('흘러넘침', 1, 0, 1, 2, ((0, 'attack_percent', 400, 10),)),
    10800401: ('설한의 쐐기', 1, 0, 1, 2, ((1, 'incoming_physical_percent', -200, -10),)),
    10800402: ('설한의 쐐기', 1, 0, 1, 2, ((1, 'incoming_physical_percent', -200, -10),)),
    10820121: ('자기암시', 1, 0, 1, 3, ((0, 'outgoing_fire_percent', 150, 10), (1, 'critical_rate_pp', 250, 10), (2, 'critical_damage_pp', 250, 10))),
    10820141: ('자기암시', 1, 0, 1, 3, ((0, 'outgoing_fire_percent', 300, 10), (1, 'critical_rate_pp', 500, 10), (2, 'critical_damage_pp', 500, 10))),
    104404032: ('소극적 저항', 1, 0, 1, 2, ((0, 'critical_damage_pp', 250, 10),)),
    104704032: ('뿌리 깊은 우정', 1, 104704012, 1, 3, ((0, 'incoming_damage_percent', -150, 10),)),
    105408011: ('사뿐한 스텝', 1, 105408011, 1, 3, ((0, 'critical_damage_pp', 100, 10),)),
    105408012: ('열정적인 스텝', 1, 105408011, 1, 3, ((0, 'critical_damage_pp', 100, 10),)),
    106404031: ('아드레날린', 1, 0, 1, 1, ((0, 'attack_percent', 100, 10), (1, 'defense_percent', 300, 10))),
    107807012: ('순회 투지', 1, 0, 1, 3, ((0, 'attack_percent', 100, 10), (1, 'outgoing_stability_points', 1, 1))),
    107807022: ('순회 투지', 1, 0, 1, 3, ((0, 'attack_percent', 300, 10), (1, 'outgoing_stability_points', 1, 1))),
}

# Positive-only reviewed defense-decrease family. The five IDs have both
# the original group 52 / negative shield_armor scalar and a reviewed label.
# Do not extrapolate to arbitrary negative stats or treat absence as false.
DEFENSE_DEBUFF_IDS = frozenset((252201, 252202, 252203, 252303, 340901))

def defense_debuff_ids(active_buffs):
    return sorted(b['buff_id'] for b in active_buffs if b['buff_id'] in DEFENSE_DEBUFF_IDS)


# Reviewed movement reduction family (group 53, negative max_ap).
MOVEMENT_DEBUFF_IDS = frozenset((253201, 253202, 253302))


def reviewed_debuff_evidence(active_buffs, occurrence):
    """Positive evidence only; neither a complete census nor a stack count."""
    active_buffs = tuple(active_buffs)
    ids = {b['buff_id'] for b in active_buffs}
    families = (('target_defense_debuff', set(defense_debuff_ids(active_buffs))),
                ('target_movement_debuff', ids & MOVEMENT_DEBUFF_IDS))
    return {field: dict(buff_ids=sorted(matched), after_occurrence=occurrence)
            for field, matched in families if matched}


def merge_debuff_observations(state, required, evidence):
    """Project reviewed positives without inventing an exact debuff count."""
    if not isinstance(state, dict):
        raise ValueError('디버프 관측 상태 입력 오류')
    matched = {k: v for k, v in evidence.items() if k in required}
    for field in matched:
        if field in state and state[field] is not True:
            raise ValueError('타격 시점 디버프 관측과 입력 불일치')
    if evidence and 'target_debuff_count' in required and state.get('target_debuff_count') == 0:
        raise ValueError('활성 디버프 관측과 대상 디버프 개수 0 불일치')
    if evidence and 'target_debuff_count' in required:
        # A positive lower bound is not an exact count; retain caller input.
        matched['target_debuff_count_lower_bound'] = dict(
            minimum=1, buff_ids=sorted({i for v in evidence.values() for i in v['buff_ids']}),
            after_occurrence=max(v['after_occurrence'] for v in evidence.values()))
    return dict(state, **{k: True for k in matched if k in required}), matched
