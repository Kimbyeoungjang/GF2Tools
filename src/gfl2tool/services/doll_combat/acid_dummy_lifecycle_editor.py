"""Single-target, explicitly scheduled enemy boundaries for the account editor.

No inferred enemy actions, final-turn ticks, or actual tick formula claims.
"""
from .receipts import _bool, _int, _shape


def lifecycle_template(turns):
    if turns[-1] < 2:
        raise ValueError('독성 수명 연구는 2턴 이상 필요')
    return dict(confirmed_boundary_schedule=False, confirmed_tick_hypothesis=False,
                initial_acid_duration=None, initial_toxic_duration=None,
                boundaries=[dict(before_turn=t, attack=None, factor_permille=None,
                                 tick_order=None, duration_order=None)
                            for t in range(2, turns[-1]+1)])


def build_lifecycle(profile, turns, stacks, *, target_id=1):
    """Exactly one enemy action end and duration step per declared gap.

    A terminal tick after the final allied action is outside this scope.
    """
    _shape(profile, lifecycle_template(turns))
    for k in ('confirmed_boundary_schedule', 'confirmed_tick_hypothesis'):
        if not _bool(profile[k]):
            raise ValueError('적 경계 일정 및 틱 피해 가설 명시 확인 필요')
    duration = _int(profile['initial_acid_duration'], 1 if stacks else 0,
                    2 if stacks else 0, '초기 강산 수명')
    toxic = _int(profile['initial_toxic_duration'], 0, 2, '초기 독성 수명')
    rows = profile['boundaries']
    if type(rows) is not list or len(rows) != turns[-1]-1:
        raise ValueError('턴 사이 적 행동 및 수명 경계 전체 입력 필요')
    events = []
    for turn, row in enumerate(rows, 2):
        _shape(row, ('before_turn','attack','factor_permille','tick_order','duration_order'))
        if type(row['before_turn']) is not int or row['before_turn'] != turn:
            raise ValueError('적 경계 턴 순서 불일치')
        if row['tick_order'] not in ('tick_first','grant_first') or row['duration_order'] not in ('before_action_end','after_action_end'):
            raise ValueError('틱/독성 부여 및 수명 감소 순서 선택 필요')
        common = dict(before_turn=turn,target_id=target_id,boundary_id=turn)
        tick = dict(common,event='target_action_end',attack=_int(row['attack'],1,10**9,'틱 참조 공격력'),
                    tick_order=row['tick_order'],tick_target_ids=[target_id],tick_damage_factors=[dict(target_id=target_id,
                    factor_permille=_int(row['factor_permille'],0,10000,'틱 피해 배율'))])
        step = dict(common,event='duration_step')
        events.extend([step,tick] if row['duration_order']=='before_action_end' else [tick,step])
    return dict(initial_stacks=[dict(target_id=target_id,stacks=stacks,duration=duration)] if stacks else [],
                boundaries=events, assume_no_other_stack_changes=True, assume_hit_grants_before_thresholds=True,
                assume_new_own_grant_one=True, assume_explicit_enemy_boundaries_complete=True,
                assume_threshold_refresh=True, assume_provider_alive=True,
                toxic_lifecycle=dict(initial_durations=[dict(target_id=target_id,duration=toxic)] if toxic else [],
                    assume_static_distances=True,assume_death_spread_refresh=True,assume_no_other_toxic_changes=True),
                tick_damage=dict(assume_nominal_times_explicit_factor_floor=True,assume_no_tick_stability_damage=True,
                    assume_simultaneous_tick_hits_then_death_chain=True,assume_no_other_tick_effects=True))
