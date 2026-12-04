"""Klukai displayed resource and key-variant candidates; not an auto cast engine."""
from .receipts import _shape, _int, _events, _bool


def nominal_resource_step(counter, cooldown, gain, rank):
    """Shared displayed threshold model, not a runtime-confirmed mapping."""
    count, remaining = divmod(counter+gain,3)
    return remaining, max(0,cooldown-count*(1 if rank<2 else 2)), count


def resource_observations(module, allowed, state, rank):
    _shape(state, ('keys','initial_counter','initial_cooldown','events'))
    keys = state['keys']
    if module.DOLL_ID!=1052 or type(keys) is not list or any(type(k) is not int or k not in (205201,205204) for k in keys) or len(keys)!=len(set(keys)):
        raise ValueError('검토된 클루카이 자원 키 필요')
    counter = _int(state['initial_counter'],0,2,'누적 지수 기록')
    cooldown = _int(state['initial_cooldown'],0,64,'결전기 쿨타임')
    rows, sources = [], set()
    for e in _events(state['events']):
        _shape(e,('event','occurrence','isolated_observed','source_id','observed_gain','counter_after','cooldown_after'))
        if e['isolated_observed'] is not True:
            raise ValueError('분리 지수 관측 필요')
        source = _int(e['source_id'],1,1000000,'원인 번호')
        kind = e['event']
        if (kind,source) in sources:
            raise ValueError('중복 지수 원인')
        sources.add((kind,source))
        if kind in ('own_active_damage','ally_acid_damage'):
            gain = 1
        elif kind=='single_enemy_turn_start' and 205201 in keys:
            gain = 2
        elif kind=='ally_support_attack' and 205204 in keys:
            gain = 1
        else:
            raise ValueError('확인된 자원 원인 및 키 필요')
        observed = _int(e['observed_gain'],0,64,'관측 지수 획득')
        remaining = _int(e['counter_after'],0,2,'잔여 누적 기록')
        after = _int(e['cooldown_after'],0,64,'관측 쿨타임')
        nominal_remaining, nominal_after, count = nominal_resource_step(counter,cooldown,gain,rank)
        rows.append(dict(occurrence=e['occurrence'],event=kind,source_id=source,nominal_gain=gain,
                         gain_error=observed-gain,counter_before=counter,nominal_counter_after=nominal_remaining,
                         observed_counter_after=remaining,counter_error=remaining-nominal_remaining,
                         cooldown_before=cooldown,nominal_cooldown_after=nominal_after,observed_cooldown_after=after,
                         cooldown_error=after-nominal_after,nominal_threshold_count=count,
                         nominal_extra_acid_grant_candidate=rank>=2 and count>0))
        # Use the observed state, never rewrite a discrepancy into the next input.
        counter, cooldown = remaining, after
    return dict(events=rows,final_counter=counter,final_cooldown=cooldown,raw_counter_mapping_confirmed=False,
                automatic_recast=False,damage_scoring=False)


def nominal_drift_recast(rank, hits, kills, boss):
    return kills>=2 if rank<3 else hits>=2 or boss


def drift_observations(module, allowed, state, rank):
    _shape(state,('keys','skill_id','hit_count','kill_count','boss_hit','recast_used'))
    keys = state['keys']
    if module.DOLL_ID!=1052 or type(keys) is not list or any(type(k) is not int or k not in (205202,205205) for k in keys) or len(keys)!=len(set(keys)):
        raise ValueError('페이탈 드리프트 검토 키 필요')
    normal = 10520401 if rank<3 else 10520402 if rank<6 else 10520403
    sid = _int(state['skill_id'],1,10**10,'스킬 ID')
    narrowed = 205205 in keys
    if normal not in allowed or sid!=normal+(10 if narrowed else 0):
        raise ValueError('돌파 및 고유키 경로 일치 필요')
    hits = _int(state['hit_count'],0,64,'명중 수')
    kills = _int(state['kill_count'],0,hits,'처치 수')
    boss, used = state['boss_hit'], state['recast_used']
    _bool(boss)
    _bool(used)
    if boss and not hits:
        raise ValueError('보스 명중 수 불일치')
    qualifies = nominal_drift_recast(rank,hits,kills,boss)
    width = 7 if rank==6 else 5
    return dict(skill_id=sid,child_skill_id=sid*10+1,nominal_coefficient_permille=1000,
                nominal_stability=2,nominal_width=3 if narrowed else width,
                narrowed_bonus_percent=(width-3)*10 if narrowed else 0,
                hit_count_bonus_percent=(50 if boss else min(50,hits*10)) if rank>=3 else 0,
                single_target_key_bonus_percent=30 if hits==1 and 205202 in keys else 0,
                recast_eligible=qualifies and not used,recast_limit=1,cover_ignore_displayed=rank==6,
                raw_variant_selection_confirmed=False,automatic_recast=False,damage_scoring=False)
