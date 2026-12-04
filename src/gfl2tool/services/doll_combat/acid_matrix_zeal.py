"""Explicit action-snapshot Klukai zeal hypothesis; no inferred special damage bonuses."""
from .receipts import _bool, _int, _shape


def configure_zeal(cfg, rank):
    _shape(cfg, ('initial_stacks','leap_key','assume_action_start_snapshot',
                 'assume_resource_occurrence_granularity','assume_base_excludes_zeal',
                 'assume_tick_coefficient_only','assume_no_other_zeal_changes'))
    if any(v is not True for k,v in cfg.items() if k.startswith('assume_')):
        raise ValueError('호승심 격리 가정 필요')
    cap = 8 if rank<2 else 12
    return dict(cfg,initial_stacks=_int(cfg['initial_stacks'],0,cap,'초기 호승심'),
                leap_key=_bool(cfg['leap_key']),cap=cap)


def advance_zeal(cfg, rank, stacks, leaf, resource_events):
    action = leaf['actions'][0]
    causes = []
    if leaf['complete']:
        if rank<2:
            if action['doll_id']==1052:
                causes.append('own_skill_end')
        else:
            causes.extend(e['cause'] for e in resource_events if e['cause'] in
                          ('own_active_damage','ally_acid_damage','ally_acid_support_damage'))
    current = stacks
    events = []
    for cause in causes:
        updated = min(cfg['cap'],current+1)
        events.append(dict(cause=cause,stacks_before=current,stacks_after=updated))
        current = updated
    return current,dict(stacks_before=stacks,stacks_after=current,cap=cfg['cap'],events=events,
                        outgoing_acid_bonus_permille=50*stacks,actual_timing_confirmed=False)
