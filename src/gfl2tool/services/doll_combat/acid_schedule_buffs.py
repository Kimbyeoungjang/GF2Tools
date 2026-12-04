"""Opt-in attack-local nominal terms, not a complete game buff simulator."""
from .acid_attack_buffs import RULES
from .acid_element_context import ACID_SKILLS
from .acid_schedule_nominal import ULT
from .receipts import _bool, _int, _shape

# Imprints are intentionally not managed here: their preparation/consumption
# has not been linked to this schedule. All managed IDs are reserved even at 0.
MANAGED = frozenset(RULES) - {102109071, 105209072}


def _facts(rows, expected, fields, value, check):
    if type(rows) is not list or len(rows) != len(expected):
        raise ValueError('버프 조건별 완전한 목록 필요')
    result = {}
    for row in rows:
        _shape(row, (*fields, value))
        key = tuple(_int(row[k], 1, 1000000, k) for k in fields)
        if key not in expected or key in result:
            raise ValueError('버프 조건 중복 또는 타격 연결 불일치')
        result[key] = check(row[value])
    return result


def compile_schedule_buffs(plan, replays, rosters, mapping, state_models):
    """Use declared hit topology, explicit movement/debuff/boss facts and zeal clock."""
    _shape(plan, ('variants',))
    configs = plan['variants']
    if type(configs) is not list or len(configs) != len(replays):
        raise ValueError('모든 조합의 버프 계획 필요')
    models = {m['variant_id']:m['nominal'] for m in state_models}
    seen, output, summaries = set(), [], []
    for config in configs:
        _shape(config, ('variant_id','initial_zeal','boss_hits','support_movement','acid_debuff_counts'))
        vid = config['variant_id']
        if type(vid) is not str or vid not in replays or vid in seen:
            raise ValueError('고유 조합 버프 계획 필요')
        seen.add(vid)
        replay, roster = replays[vid], rosters[vid]
        if replay['status'] != 'legal_under_supplied_rules':
            raise ValueError('실행 가능한 명목 스케줄에만 버프 계획 지원')
        kr = roster.get(1052,{}).get('rank')
        pr = roster.get(1021,{}).get('rank')
        zeal = config['initial_zeal']
        if kr is None:
            if zeal is not None:
                raise ValueError('클루카이 없는 호승심 입력')
        else:
            zeal = _int(zeal,0,8 if kr<2 else 12,'초기 호승심')
        keys = set(roster.get(1052,{}).get('loadout',{}).get('other_key_ids',[]))
        leap = models[vid]['peritya_leap']
        if pr is not None and leap is None:
            raise ValueError('페리티아 도약 여부 명시 필요')
        facts = {(f['turn'],f['action_index']):f for f in models[vid]['facts']}
        supports = {(e['turn'],e['support_index']):e for e in replay['nominal']['support_candidates']}
        groups = {}
        hits = [h for h in mapping if h['variant_id']==vid]
        for h in hits:
            groups.setdefault((h['turn'],h['action_index'],h.get('support_index',0)),[]).append(h)
        boss_expected = {k[:2] for k,g in groups.items() if kr is not None and kr>=3 and g[0]['skill_id'] in ULT}
        movement_expected = {(h['turn'],h['support_index']) for h in hits if h['skill_id'] in (102108011,102108031)}
        debuff_expected = {(h['case_id'],) for h in hits if h['doll_id']==1021 and leap and h['skill_id'] in ACID_SKILLS}
        bosses = _facts(config['boss_hits'],boss_expected,('turn','action_index'),'boss_hit',_bool)
        movement = _facts(config['support_movement'],movement_expected,('turn','support_index'),'remaining_movement',lambda n:_int(n,0,64,'잔여 이동력'))
        debuffs = _facts(config['acid_debuff_counts'],debuff_expected,('case_id',),'debuff_count',lambda n:_int(n,0,64,'디버프 수'))
        initial, transitions = zeal, []
        for a in replay['actions']:
            turn, idx, did, sid = a['turn'],a['action_index'],a['doll_id'],a['resolved_skill_id']
            key = turn,idx
            group = groups.get((*key,0),[])
            if group:
                for h in group:
                    terms, unresolved = _direct_terms(h,group,kr,pr,zeal,keys,bosses.get(key,False),debuffs)
                    output.append(_entry(h,terms,unresolved))
            if zeal is not None:
                positive = bool(facts.get(key,{}).get('positive_targets'))
                gain = int(did==1052) if kr<2 else int(positive and ((did==1052 and sid!=10520101) or (did!=1052 and sid in ACID_SKILLS)))
                zeal = _gain(zeal,gain,kr,transitions,turn,idx,'cast_end')
            for (t,n), e in supports.items():
                if (t,e['action_index']) != key:
                    continue
                for h in groups[(*key,n)]:
                    terms, unresolved = [], []
                    if e['skill_id']==102109081:
                        unresolved.append('enhanced_support_movement_link_unconfirmed')
                        _add(terms,102109082,min(5,debuffs[(h['case_id'],)]))
                    else:
                        _add(terms,102108013 if pr<5 else 102108023 if pr<6 else 102108033,min(3,movement[t,n]))
                    output.append(_entry(h,terms,unresolved))
                if zeal is not None and kr>=2:
                    zeal = _gain(zeal,int(e['positive_damage_declared'] and e['skill_id'] in ACID_SKILLS),kr,transitions,turn,idx,'support_end',n)
        summaries.append(dict(variant_id=vid,initial_zeal=initial,final_zeal=zeal,zeal_transitions=transitions))
    output.sort(key=lambda r:r['case_id'])
    if [r['case_id'] for r in output]!=sorted(h['case_id'] for h in mapping):
        raise ValueError('버프 타격 연결 누락')
    return dict(scope='selected_nominal_attack_local_terms',cases=output,variants=sorted(summaries,key=lambda r:r['variant_id']),
                unresolved_case_ids=[r['case_id'] for r in output if r['unresolved']],
                complete_buff_state_confirmed=False,actual_damage_application_confirmed=False)


def _gain(zeal,gain,rank,rows,turn,index,cause,support_index=None):
    after = min(8 if rank<2 else 12,zeal+gain)
    if gain:
        rows.append(dict(turn=turn,action_index=index,support_index=support_index,cause=cause,before=zeal,after=after,nominal_gain=gain))
    return after


def _add(terms,bid,stacks):
    cap,_,scalar,raw = RULES[bid]
    if not 0<=stacks<=cap:
        raise ValueError('명목 버프 스택 상한 오류')
    if stacks:
        terms.append(dict(buff_id=bid,scalar=scalar,raw_permille=raw*stacks))


def _direct_terms(h,group,kr,pr,zeal,keys,boss,debuffs):
    did,sid = h['doll_id'],h['skill_id']
    terms, unresolved = [], []
    count = len({x['target_id'] for x in group})
    if did==1052:
        if sid in ACID_SKILLS:
            _add(terms,10520801 if kr<2 else 10520802,zeal)
        if sid in ULT:
            if len(group)!=count:
                unresolved.append('repeated_ultimate_target_count_unconfirmed')
            if sid in (10520411,10520412,10520413):
                _add(terms,105204131 if kr==6 else 105204111,1)
            if kr>=3:
                _add(terms,10520402,5 if boss else min(5,count))
            if 205202 in keys:
                _add(terms,105209021,int(count==1))
    elif did==1021:
        if sid in (10210401,10210402,10210403):
            if len(group)!=count:
                unresolved.append('repeated_ultimate_target_count_unconfirmed')
            _add(terms,10210401 if sid==10210401 else 10210402,min(count,3 if sid==10210401 else 5))
        if (h['case_id'],) in debuffs:
            _add(terms,102109082,min(5,debuffs[(h['case_id'],)]))
    return terms,unresolved


def _entry(h,terms,unresolved):
    return dict(case_id=h['case_id'],variant_id=h['variant_id'],terms=terms,unresolved=unresolved)
