"""RC399: explicit Peritya fixed-key research rules, not observed execution."""
from .receipts import _bool, _int, _shape

KEYS = frozenset(range(202101,202107))
EROSION = frozenset((10210501,10210502,10210511,10210512))
SUPPRESSION = frozenset((10210701,10210702,10210711,10210712))


def validate_keys(keys):
    if type(keys) is not list or len(keys)>3 or any(type(k) is not int or k not in KEYS for k in keys) or len(set(keys))!=len(keys):
        raise ValueError('페리티아 고유키 목록 오류')
    return frozenset(keys)


def key_attack_terms(keys, sid, immune, primary):
    return (150 if 202104 in keys and sid in SUPPRESSION and immune else 0,
            4 if 202106 in keys and sid in EROSION and primary else 0)


def key_checkpoint(keys, points, cap, battle_start):
    return min(cap,points+3) if battle_start and 202105 in keys else points


def key_event(keys, *, remainder, stability_damage, remaining_movement, moved_before, action_end, self_debuff_ids):
    """Explicit complete attack snapshot. Caller owns time, buff expiration and removal order."""
    remainder = _int(remainder,0,9,'안정 피해 잔여')
    damage = _int(stability_damage,0,10**6,'실제 안정 피해')
    remaining = _int(remaining_movement,0,64,'잔여 이동력')
    moved = _bool(moved_before)
    end = _bool(action_end)
    if type(self_debuff_ids) is not list or len(self_debuff_ids)>64 or any(type(i) is not int or i<=0 for i in self_debuff_ids) or len(set(self_debuff_ids))!=len(self_debuff_ids):
        raise ValueError('정화 가능한 자신의 디버프 ID 목록 필요')
    gain, rest = divmod(remainder+damage,10) if 202101 in keys else (0,remainder)
    # No automatic priority inference: supplied eligible list order is explicit.
    removed = self_debuff_ids[:2] if 202103 in keys and not moved else []
    buff = end and remaining>0 and 202102 in keys
    return dict(stability_remainder=rest,nominal_point_gain=gain,removed_debuff_ids=removed,
                remaining_debuff_ids=[i for i in self_debuff_ids if i not in removed],
                movement_buff_id=203201 if buff else None,movement_bonus=2 if buff else 0,
                movement_buff_duration=1 if buff else 0,actual_application_confirmed=False)


def configure_keys(config, units, states, checkpoint, roster):
    optional = ('state',) if isinstance(config,dict) and 'state' in config else ()
    _shape(config, ('key_ids','assume_checkpoint_before_battle_start','assume_base_excludes_key_damage','immune_target_ids')+optional)
    keys = validate_keys(config['key_ids'])
    if 1021 not in units or config['assume_base_excludes_key_damage'] is not True:
        raise ValueError('페리티아 고유키 연구 입력 오류')
    start = _bool(config['assume_checkpoint_before_battle_start'])
    if start and checkpoint!=(1,1):
        raise ValueError('전투 시작 고유키는 최초 체크포인트만 가능')
    if roster is not None and keys != frozenset(k for k in roster[1021].get('loadout',{}).get('other_key_ids',[]) if k in KEYS):
        raise ValueError('페리티아 고유키 편성 불일치')
    immune = config['immune_target_ids']
    if type(immune) is not list or any(type(i) is not int or i not in states for i in immune) or len(set(immune))!=len(immune):
        raise ValueError('이동 면역 대상 목록 오류')
    result = dict(keys=keys,immune=frozenset(immune),battle_start=start)
    if keys & {202101,202102,202103}:
        if 'state' not in config:
            raise ValueError('상태형 고유키에는 명시 연구 원장 필요')
        state = config['state']
        _shape(state, ('initial_remainder','initial_active_movement_bonus','initial_pending_movement_bonus','self_debuff_ids','assume_capped_stability_loss','assume_next_turn_movement_bonus','assume_ordered_cleanse'))
        if any(state[k] is not True for k in ('assume_capped_stability_loss','assume_next_turn_movement_bonus','assume_ordered_cleanse')):
            raise ValueError('고유키 상태 연구 가정 필요')
        remainder = _int(state['initial_remainder'],0,9,'안정 피해 잔여')
        active = _bool(state['initial_active_movement_bonus'])
        pending = _bool(state['initial_pending_movement_bonus'])
        debuffs = state['self_debuff_ids']
        key_event(keys,remainder=remainder,stability_damage=0,remaining_movement=0,moved_before=True,action_end=False,self_debuff_ids=debuffs)
        if (remainder and 202101 not in keys) or ((active or pending) and 202102 not in keys) or (debuffs and 202103 not in keys):
            raise ValueError('장착하지 않은 고유키 초기 상태')
        if start and (remainder or active or pending):
            raise ValueError('전투 시작 전에는 누적 및 이동 상승 없음')
        result['state'] = (remainder,active,pending,tuple(debuffs))
    elif 'state' in config:
        raise ValueError('상태형 고유키 장착 필요')
    return result


def key_turn(state, elapsed):
    remainder,active,pending,debuffs = state
    return (remainder,pending and elapsed==1,False,debuffs) if elapsed>0 else state


def key_state_receipt(state):
    remainder,active,pending,debuffs = state
    return dict(stability_remainder=remainder,active_movement_bonus=2 if active else 0,
                pending_next_turn_movement_bonus=2 if pending else 0,self_debuff_ids=list(debuffs),actual_application_confirmed=False)


def advance_key_state(keys,state,action,movement,regular):
    remainder,active,pending,debuffs = state
    own = action['doll_id']==1021
    hits = [h for h in action['hits'] if (own and h['hit_source']!='hypothetical_peritya_support') or h['hit_source']=='hypothetical_peritya_support']
    if not hits:
        return state,None
    damage = sum(h['before']['stability']-h['after']['stability'] for h in hits)
    receipt = key_event(keys,remainder=remainder,stability_damage=damage,
        remaining_movement=movement['remaining'] if movement else 0,
        moved_before=movement['moved_before'] if movement else True,
        action_end=own and regular,self_debuff_ids=list(debuffs))
    changed = (receipt['stability_remainder'],active,pending or bool(receipt['movement_bonus']),tuple(receipt['remaining_debuff_ids']))
    receipt.update(capped_stability_loss=damage,hit_count=len(hits),state_before=key_state_receipt(state),state_after=key_state_receipt(changed))
    return changed,receipt
