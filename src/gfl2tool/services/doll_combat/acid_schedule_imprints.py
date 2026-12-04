"""Source-owner imprint confirmations for the explicit acid research schedule.

Only original-owner paths are managed. Common keys remain transferable; other
owners continue through the existing manual confirmation contract.
"""
from .acid_schedule_nominal import BASIC, ULT
from .receipts import _bool, _shape


KEYS = {1051: (901051,'901051:105109072'), 1021: (901021,'901021:102109071'),
        1052: (901052,'901052:105209072')}


def compile_imprint_schedule(plan, replays, rosters, mapping, state_models):
    """Generate confirmations rather than duplicate common-key damage terms."""
    _shape(plan, ('variants',))
    configs=plan['variants']
    if type(configs) is not list or len(configs)!=len(replays):
        raise ValueError('전체 조합 각인 계획 필요')
    caps={m['variant_id']:{u['doll_id']:u['point_cap'] for u in m['units']} for m in state_models}
    seen, cases, summaries = set(), [], []
    for cfg in configs:
        _shape(cfg, ('variant_id','klukai_initial_ready'))
        vid=cfg['variant_id']
        if type(vid) is not str or vid not in replays or vid in seen:
            raise ValueError('고유 각인 조합 필요')
        seen.add(vid)
        replay, roster=replays[vid],rosters[vid]
        if replay['status']!='legal_under_supplied_rules':
            raise ValueError('실행 가능한 각인 계획 필요')
        equipped={d:spec[1] for d,spec in KEYS.items() if spec[0] in roster.get(d,{}).get('loadout',{}).get('common_key_ids',[])}
        ready=cfg['klukai_initial_ready']
        if 1052 in equipped:
            ready=_bool(ready)
        elif ready is not None:
            raise ValueError('클루카이 각인 없는 준비 상태 입력')
        groups={}
        for h in mapping:
            if h['variant_id']==vid:
                groups.setdefault((h['turn'],h['action_index'],h.get('support_index',0)),[]).append(h)
        events=[]
        for boundary in replay['round_boundaries']:
            turn=boundary['turn']
            if 1052 in equipped:
                points=boundary['after']['1052']['points']
                if points==caps[vid][1052]:
                    events.append(dict(turn=turn,event='nominal_prepare',before=ready,after=True,points=points))
                    ready=True
            for a in replay['actions']:
                if a['turn']!=turn:
                    continue
                index,did,sid=a['action_index'],a['doll_id'],a['resolved_skill_id']
                for key,hits in groups.items():
                    if key[:2]!=(turn,index):
                        continue
                    actor=hits[0]['doll_id']
                    auto, unresolved = {}, []
                    if actor in equipped:
                        name=equipped[actor]
                        if actor==1051:
                            auto[name]=not key[2] and sid in BASIC
                        elif actor==1021:
                            # Count unique declared targets, not repeated damage components.
                            auto[name]=not key[2] and len({h['target_id'] for h in hits})>=2
                        elif not key[2]:
                            if ready is False or sid==10520101:
                                auto[name]=False
                            elif ready is True and sid in ULT:
                                auto[name]=True
                                events.append(dict(turn=turn,action_index=index,event='nominal_consume',before=True,after=False))
                                ready=False
                            else:
                                unresolved.append('klukai_imprint_activation_or_consumption_unconfirmed')
                                events.append(dict(turn=turn,action_index=index,event='unknown_imprint_transition',before=ready,after=None))
                                ready=None
                        else:
                            unresolved.append('klukai_imprint_support_unconfirmed')
                    for h in hits:
                        cases.append(dict(case_id=h['case_id'],variant_id=vid,terms=[],unresolved=list(unresolved),managed_ids=[],key_confirmations=dict(auto)))
        summaries.append(dict(variant_id=vid,events=events,final_klukai_ready=ready,managed_doll_ids=sorted(equipped)))
    cases.sort(key=lambda r:r['case_id'])
    if [r['case_id'] for r in cases]!=sorted(h['case_id'] for h in mapping):
        raise ValueError('각인 타격 연결 누락')
    return dict(scope='original_owner_nominal_imprint_confirmations',cases=cases,variants=sorted(summaries,key=lambda r:r['variant_id']),
                unresolved_case_ids=[r['case_id'] for r in cases if r['unresolved']],actual_damage_application_confirmed=False)
