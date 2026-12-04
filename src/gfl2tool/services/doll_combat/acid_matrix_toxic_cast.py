"""Opt-in single declared hit toxic grants and forced death-effect research.

No area hit roster or new direct modifiers inferred.
"""
from .acid_matrix_global_ultimate import configure_global_ultimate
from .receipts import _bool, _int, _shape
from .acid_schedule_vitals import LIMIT

TOXIC_CASTS = frozenset((10520701,10520702,10520703))
PREGRANT_ULTS = frozenset((10520402,10520403,10520412,10520413))


def configure_toxic_cast(cfg, states, rank, options, *, spatial=False):
    _shape(cfg, ('forced_damage','normal_grant_timing','count_forced_for_tusk',
                 'assume_declared_single_hit_only','assume_only_tracked_acid_debuffs',
                 'assume_direct_operands_action_start','assume_forced_after_deaths_and_tusk',
                 'assume_no_rank6_global_activation','assume_no_other_cast_effects') + (('global_ultimate',) if isinstance(cfg,dict) and 'global_ultimate' in cfg else ()))
    global_enabled = 'global_ultimate' in cfg
    if cfg['assume_no_rank6_global_activation'] is not (not global_enabled) or any(v is not True for k,v in cfg.items() if k.startswith('assume_') and k!='assume_no_rank6_global_activation'):
        raise ValueError('독성 시전 격리 가정 필요')
    if cfg['normal_grant_timing'] not in ('before_hit','after_hit'):
        raise ValueError('독성 일반 부여 순서 가정 필요')
    sid = 10520701 if rank==0 else 10520702 if rank<5 else 10520703
    candidates = {a['skill_id'] for choices in options.values() for a,_ in choices}
    if (candidates & TOXIC_CASTS)-{sid}:
        raise ValueError('독성 시전 돌파 불일치')
    if not candidates & (TOXIC_CASTS|PREGRANT_ULTS):
        raise ValueError('독성 시전 후보 필요')
    raw = cfg['forced_damage']
    if type(raw) is not list or len(raw)>len(states)**2:
        raise ValueError('강제 폭발 명시 피해 목록 필요')
    damage = {}
    for row in raw:
        _shape(row, ('origin','target_id','damage'))
        a,b = (_int(row[k],1,1000000,'강제 폭발 대상') for k in ('origin','target_id'))
        if a not in states or b not in states or (a,b) in damage:
            raise ValueError('강제 폭발 대상 중복 또는 미등록')
        damage[a,b] = _int(row['damage'],0,LIMIT,'강제 폭발 피해')
    # Keep config JSON-compatible; the replay indexes validated rows locally.
    result = dict(cfg,rank=rank,skill_id=sid,count_forced_for_tusk=_bool(cfg['count_forced_for_tusk']))
    if global_enabled:
        result['global_ultimate'] = configure_global_ultimate(cfg['global_ultimate'],states,rank,candidates,spatial=spatial)
    return result


def toxic_cast_plan(cfg, acid, toxic, action, tid):
    sid = action['skill_id']
    if sid not in TOXIC_CASTS|PREGRANT_ULTS:
        return None
    pre = sid in PREGRANT_ULTS or (cfg['rank']>=5 and (tid in acid or tid in toxic)) or cfg['normal_grant_timing']=='before_hit'
    return dict(target_id=tid,skill_id=sid,pregrant=pre,postgrant=not pre,
                force=sid in TOXIC_CASTS and cfg['rank']>=1,
                duration=2,granted_target_ids=[],forced_candidate_ids=[],
                existing_toxic_at_action_start=tid in toxic,
                nominal_existing_toxic_bonus_percent=(15 if cfg['rank']==0 else 30) if sid in TOXIC_CASTS else 0,
                global_rank6_activation_included=False,actual_activation_confirmed=False)
