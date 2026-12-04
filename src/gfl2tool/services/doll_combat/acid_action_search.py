"""Bounded exhaustive candidate replay, not game AI or damage optimization."""
from copy import deepcopy
from itertools import product
from math import factorial

from .receipts import _int, _shape
from .acid_schedule_state import _config, _replay

MAX_CANDIDATES = 256


def _orders(actions, permute, limit=MAX_CANDIDATES):
    # Preserve the primary/extra order of each doll; interleave dolls only.
    if not permute:
        return [tuple(range(len(actions)))]
    groups = {}
    for i, a in enumerate(actions):
        blocks = groups.setdefault(a['doll_id'], [])
        if a.get('kind')=='recast':
            if not blocks or blocks[-1][-1]!=i-1 or len(blocks[-1])!=1:
                raise ValueError('재시전은 직전 결전기와 연속 필요')
            blocks[-1].append(i)
        else:
            blocks.append([i])
    count = factorial(sum(len(g) for g in groups.values()))
    for indices in groups.values():
        count //= factorial(len(indices))
    if count > limit:
        raise ValueError('행동 탐색 256개 상한 초과')
    results = []

    def visit(prefix, offsets):
        if len(prefix)==len(actions):
            results.append(tuple(prefix))
            if len(results)>MAX_CANDIDATES:
                raise ValueError('행동 탐색 256개 상한 초과')
            return
        for did, indices in groups.items():
            n = offsets.get(did,0)
            if n<len(indices):
                visit(prefix+indices[n], {**offsets,did:n+1})

    visit([], {})
    return sorted(results)


def _targets(slots):
    targets = {}
    for slot in slots:
        targets.setdefault((slot['turn'],slot['action_index']),[]).append(slot['target_id'])
    return targets


def enumerate_action_candidates(config, rounds, model, roster, resolve_hits, compile_casts, *, include_replay=False, candidate_limit=MAX_CANDIDATES, extended_state=False):
    """Enumerate declared skill alternatives and within-turn interleavings.

    Facts travel with action identity, not ordinal. Never reuse damage receipts.
    All skill cooldowns remain in the state even when a candidate omits them.
    """
    _shape(config, ('variant_id','domains','permute_turns','extra_skill_rules'))
    if config['variant_id']!=model['variant_id']:
        raise ValueError('행동 탐색 조합 불일치')
    if any(e['after_action'] for e in model['effects']) or (not extended_state and (any(a['kind']=='recast' for turn in rounds for a in turn) or model.get('mechty_awaken',{}).get('after_action',0))):
        raise ValueError('행동 탐색은 재시전/행동 종료 외부 효과/행동 종료 각성 미지원')
    compile_casts(rounds,roster,True,resolve_hits,1)
    base = deepcopy(model)
    has_nominal = 'nominal' in base
    baseline_facts = {(f['turn'],f['action_index']):{k:v for k,v in f.items() if k not in ('turn','action_index')}
                      for f in base.get('nominal',{}).get('facts',[])}
    choices = {(t,i):[(deepcopy(a),deepcopy(baseline_facts.get((t,i))))]
               for t,actions in enumerate(rounds,1) for i,a in enumerate(actions,1)}
    domains = config['domains']
    if type(domains) is not list or len(domains)>len(choices):
        raise ValueError('행동 탐색 후보 목록 오류')
    locked = {(t,i+offset) for t,actions in enumerate(rounds,1) for i,a in enumerate(actions,1) if a['kind']=='recast' for offset in (-1,0)}
    seen = set()
    for d in domains:
        _shape(d, ('turn','action_index','alternatives'))
        key = (_int(d['turn'],1,len(rounds),'탐색 턴'),_int(d['action_index'],1,12,'탐색 행동'))
        if key not in choices or key in seen:
            raise ValueError('행동 탐색 경계 중복 또는 미등록')
        seen.add(key)
        if key in locked:
            raise ValueError('재시전 연속 묶음의 스킬/대상 대안 미지원')
        alternatives = d['alternatives']
        if type(alternatives) is not list or not 1<=len(alternatives)<=4:
            raise ValueError('행동별 추가 후보 1~4개 필요')
        a = choices[key][0][0]
        for option in alternatives:
            _shape(option, ('skill_position','target_ids','fact'))
            candidate = dict(a,skill_position=option['skill_position'],target_ids=deepcopy(option['target_ids']))
            if any(candidate==other for other,_ in choices[key]):
                raise ValueError('동일 행동 후보 중복')
            if (has_nominal and bool(candidate['target_ids'])) != isinstance(option['fact'],dict) or (not isinstance(option['fact'],dict) and option['fact'] is not None):
                raise ValueError('후보별 명목 명중 조건 필요')
            if isinstance(option['fact'],dict) and {'turn','action_index'} & option['fact'].keys():
                raise ValueError('후보 명중 조건에는 행동 경계 자동 연결')
            choices[key].append((candidate,deepcopy(option['fact'])))
    turns = config['permute_turns']
    if type(turns) is not list or len(turns)>len(rounds):
        raise ValueError('순서 탐색 턴 목록 오류')
    for t in turns:
        _int(t,1,len(rounds),'순서 탐색 턴')
    if len(set(turns))!=len(turns):
        raise ValueError('순서 탐색 턴 중복')
    count = 1
    for group in choices.values():
        count *= len(group)
        if count>candidate_limit:
            raise ValueError('행동 탐색/장비 행렬 256개 상한 초과')
    orders = []
    for t,a in enumerate(rounds,1):
        order = _orders(a,t in turns,candidate_limit//count)
        orders.append(order)
        count *= len(order)
    rules = config['extra_skill_rules']
    if type(rules) is not list or len(rules)>len(roster):
        raise ValueError('추가 스킬 규칙 목록 오류')
    units = {u['doll_id']:u for u in base['units']}
    seen = set()
    for row in rules:
        _shape(row, ('doll_id','skills'))
        did = _int(row['doll_id'],1,1000000,'추가 규칙 인형')
        if did not in units or did in seen or type(row['skills']) is not list or not 1<=len(row['skills'])<=4:
            raise ValueError('추가 스킬 규칙 인형 중복 또는 미등록')
        seen.add(did)
        units[did]['skills'].extend(deepcopy(row['skills']))
    # Compile all candidates before replay. Every rule must refer to a skill
    # actually present in at least one plan, and every such skill needs a rule.
    compiled = []
    used = {did:set() for did in roster}
    keys = list(choices)
    for selection in product(*(range(len(choices[k])) for k in keys)):
        selected = {k:choices[k][i] for k,i in zip(keys,selection,strict=True)}
        for order in product(*orders):
            candidate_rounds, facts, origins = [], [], []
            for t, indexes in enumerate(order,1):
                actions = []
                for i, original in enumerate(indexes,1):
                    a,f = selected[t,original+1]
                    actions.append(a)
                    origins.append(dict(turn=t,action_index=i,original_index=original+1))
                    if f is not None:
                        facts.append(dict(f,turn=t,action_index=i))
                candidate_rounds.append(actions)
            slots,casts = compile_casts(candidate_rounds,roster,True,resolve_hits,1)
            for a in casts:
                used[a['doll_id']].add(a['skill_id'])
            compiled.append((candidate_rounds,facts,origins,casts,_targets(slots),slots))
    for did,u in units.items():
        if any(not isinstance(r,dict) or type(r.get('skill_id')) is not int for r in u['skills']) or {r['skill_id'] for r in u['skills']}!=used[did]:
            raise ValueError('탐색 전체 스킬 규칙 일치 필요')
    rows = []
    for rounds_,facts,origins,casts,targets,slots in compiled:
        m = deepcopy(base)
        if has_nominal:
            m['nominal']['facts'] = facts
        if extended_state:
            moved = {(o['turn'],o['original_index']):o['action_index'] for o in origins}
            for recast in m.get('nominal',{}).get('klukai_recasts',[]):
                key = (_int(recast['turn'],1,len(rounds),'재시전 턴'),_int(recast['action_index'],2,12,'재시전 경계'))
                if key not in locked or key not in moved:
                    raise ValueError('재시전 경계 미등록')
                recast['action_index'] = moved[key]
            awaken = m.get('mechty_awaken')
            if awaken is not None and awaken.get('after_action',0):
                key = (_int(awaken['turn'],1,len(rounds),'각성 턴'),_int(awaken['after_action'],1,12,'각성 경계'))
                if key not in moved:
                    raise ValueError('각성 경계 미등록')
                awaken['after_action'] = moved[key]
        replay = _replay(*_config(m,roster,casts,len(rounds),targets,resolve_hits,allow_unused_skills=True),casts,len(rounds))
        rows.append(dict(candidate_id=len(rows)+1,rounds=deepcopy(rounds_),action_origins=origins,
                         status=replay['status'],completed_actions=len(replay['actions']),
                         blocked_action=replay['blocked_action'],final_state=replay['final_state'],
                         support_candidate_count=len(replay.get('nominal',{}).get('support_candidates',[]))))
        if include_replay:
            rows[-1].update(replay=replay, slots=slots, replay_model=m)
    return dict(scope='exhaustive_declared_action_domains_only',variant_id=model['variant_id'],
                candidate_count=count,legal_count=sum(r['status']=='legal_under_supplied_rules' for r in rows),
                candidates=rows,actual_action_legality_confirmed=False,damage_ranked=False,
                damage_receipts_reused=False,all_inventory_or_actions_searched=False)
