"""Explicit toxic spread and death-chain receipts; no inferred kills or automatic casts."""
from fractions import Fraction

from .klukai_acid import _basis, _burst, _id, _unique
from .klukai_extensions import _tusk_hit, precision_observations
from .receipts import _shape, _int, _bool, _events
from .springfield_overflow import _amount


def _targets(items, cap):
    if type(items) is not list or not 1<=len(items)<=64:
        raise ValueError('적 초기 상태 1~64개 필요')
    result = {}
    for row in items:
        _shape(row, ('target_id','hp','shield','acid_stacks','toxic_active'))
        target = _id(row['target_id'])
        if target in result:
            raise ValueError('중복 적 ID')
        result[target] = dict(hp=_amount(row['hp'],'초기 체력',True),shield=_amount(row['shield'],'초기 보호막'),
                              acid=_int(row['acid_stacks'],0,cap,'초기 강산 주입'),toxic=_bool(row['toxic_active']))
    return result


def _distances(items, targets, center):
    if type(items) is not list or len(items)>64:
        raise ValueError('거리 후보 목록 필요')
    distances = {}
    for row in items:
        _shape(row, ('target_id','distance'))
        target = _id(row['target_id'])
        distance = _int(row['distance'],0,1000000,'거리')
        if target not in targets or target in distances or (target==center)!=(distance==0) or (target!=center and not targets[target]['hp']):
            raise ValueError('거리 중심/생존/중복 대상 오류')
        distances[target] = distance
    if center not in distances:
        raise ValueError('중심 대상 필요')
    return distances


def _grants(ids, eligible, targets):
    if type(ids) is not list or len(ids)>64:
        raise ValueError('독성 침투 부여 관측 필요')
    ids = [_id(i) for i in ids]
    if len(ids)!=len(set(ids)) or not set(ids)<=eligible:
        raise ValueError('독성 침투 범위 또는 중복 부여 오류')
    for i in ids:
        targets[i]['toxic'] = True
    return sorted(ids)


def _loss(row, target):
    before = _amount(row['hp_before'],'체력 이전')
    after = _amount(row['hp_after'],'체력 이후')
    shield_before = _amount(row['shield_before'],'보호막 이전')
    shield_after = _amount(row['shield_after'],'보호막 이후')
    offered = _amount(row['damage_offered'],'상한 전 피해')
    if (before,shield_before)!=(target['hp'],target['shield']) or not before or after>before or shield_after>shield_before:
        raise ValueError('피해 전후 체력/보호막 불연속')
    hp_loss, shield_loss = before-after, shield_before-shield_after
    if hp_loss+shield_loss>offered:
        raise ValueError('상한 전 피해 초과')
    target.update(hp=after,shield=shield_after)
    return dict(exact_hp_lost=str(hp_loss),exact_shield_consumed=str(shield_loss),exact_applied_damage=str(hp_loss+shield_loss),
                exact_observed_offered=str(offered),killed=not after)


def _death(target, row, occurrence, pending):
    if not row['hp']:
        row['acid'] = 0
        if row['toxic']:
            pending[target] = occurrence


def _checkpoint(targets):
    return dict(alive_ids=sorted(i for i,v in targets.items() if v['hp']),
                acid_ids=sorted(i for i,v in targets.items() if v['hp'] and v['acid']),
                toxic_ids=sorted(i for i,v in targets.items() if v['hp'] and v['toxic']))



def _precision(e, module, allowed, rank, targets, seen, pending):
    """An isolated two-phase receipt; intermediate effects must not be hidden."""
    fields = ('hp_before','hp_after','shield_before','shield_after','damage_offered')
    _shape(e, ('event','occurrence','isolated_observed','source_id','skill_id','target_id','cast_distance',
               'attack','primary','candidates','candidate_list_complete','hits','cooldown_before','cooldown_after','observed_gain'))
    source = _id(e['source_id'])
    _unique(seen, ('direct_attack',source))
    center = _id(e['target_id'])
    if center not in targets:
        raise ValueError('초기 적 명단 필요')
    primary = e['primary']
    _shape(primary, ('observed_basis',)+fields)
    before = targets[center]
    receipt = dict(target_id=center,acid_stacks_before=before['acid'],toxic_active_before=before['toxic'],**_loss(primary,before))
    _death(center,before,e['occurrence'],pending)
    distances = _distances(e['candidates'],targets,center)
    if _bool(e['candidate_list_complete']) and set(distances)!=({i for i,v in targets.items() if v['hp']}|{center}):
        raise ValueError('추가 공격 전체 후보 명단 불일치')
    if type(e['hits']) is not list or len(e['hits'])>64:
        raise ValueError('추가 공격 명중 목록 필요')
    reduced = {k:e[k] for k in ('skill_id','target_id','cast_distance','attack','candidates','candidate_list_complete','cooldown_before','cooldown_after','observed_gain')}
    reduced['primary'] = dict(observed_basis=primary['observed_basis'],killed=receipt['killed'])
    reduced['hits'] = []
    losses = {}
    for h in e['hits']:
        _shape(h, ('target_id','observed_basis')+fields)
        i = _id(h['target_id'])
        if i not in distances or i in losses or not targets[i]['hp'] or distances[i]>3:
            raise ValueError('추가 공격 생존/범위/중복 오류')
        v = targets[i]
        r = dict(target_id=i,acid_stacks_before=v['acid'],toxic_active_before=v['toxic'],**_loss(h,v))
        losses[i] = r
        reduced['hits'].append(dict(target_id=i,acid_stacks=v['acid'],observed_basis=h['observed_basis'],killed=r['killed']))
        _death(i,v,e['occurrence'],pending)
    detail = precision_observations(module,allowed,reduced,rank)
    receipt.update(detail['primary'],phase='primary')
    secondary = [dict(losses[h['target_id']],**{k:v for k,v in h.items() if k not in ('target_id','killed')},phase='secondary') for h in detail['secondary_hits']]
    hits = [receipt]+secondary
    detail.update(source_id=source,observed_hits=hits,positive_damage=any(Fraction(h['exact_applied_damage'])>0 for h in hits),
                  cooldown_before=e['cooldown_before'],cooldown_after=e['cooldown_after'],observed_gain=e['observed_gain'],
                  intermediate_effects_supported=False,source_identity_confirmed=False)
    return detail


def _passive_checkpoint(targets, zeal, counter):
    return dict(zeal=zeal,tusk_counter=counter,targets={i:dict(acid=v['acid'],toxic=v['toxic'],alive=bool(v['hp'])) for i,v in targets.items()})

def chain_observations(module, allowed, state, rank):
    extended = 'passive_initial' in state
    _shape(state, ('keys','targets','events')+ (('passive_initial',) if extended else ()))
    keys = state['keys']
    if type(keys) is not list or any(type(k) is not int or k not in (*range(205201,205207),901052,921052) for k in keys) or len(set(keys))!=len(keys) or len(set(keys)&set(range(205201,205207)))>3:
        raise ValueError('클루카이 키 목록 오류')
    if module.DOLL_ID!=1052:
        raise ValueError('클루카이 관측 필요')
    normal = 10520401 if rank<3 else 10520402 if rank<6 else 10520403
    if 205205 in keys:
        allowed = (allowed-{normal})|{normal+10}
    cap = 10 if rank<2 else 15
    radius = 4 if rank>=5 else 3
    buff = 340701 if rank==0 else 340702 if rank<5 else 340703
    targets = _targets(state['targets'],cap)
    pending, seen, rows = {}, set(), []
    total = Fraction(0)
    cancelled = []
    zeal_cap = 8 if rank<2 else 12
    zeal, tusk_counter = 0, 0
    leap = 921052 in keys
    attack_sources, basic_sources, counter_sources, external_positive = {}, set(), set(), set()
    direct_total, tick_total, tusk_total = Fraction(0), Fraction(0), Fraction(0)
    if extended:
        initial = state['passive_initial']
        _shape(initial, ('zeal','tusk_counter'))
        zeal = _int(initial['zeal'],0,zeal_cap,'초기 호승심')
        tusk_counter = _int(initial['tusk_counter'],0,99999,'초기 터스크 기록')
        if tusk_counter and not leap:
            raise ValueError('도약키 장착 필요')
    alive = True
    common = ('event','occurrence','isolated_observed')
    loss_fields = ('hp_before','hp_after','shield_before','shield_after','damage_offered')
    for e in _events(state['events']):
        n, kind = e['occurrence'], e.get('event')
        if not alive or e.get('isolated_observed') is not True:
            raise ValueError('생존 부여자의 명시적 격리 관측 필요')
        if kind=='provider_death':
            _shape(e,common)
            alive = False
            cancelled.extend(sorted(pending))
            pending.clear()
            for row in targets.values():
                row.update(acid=0,toxic=False)
            rows.append(dict(event=kind,occurrence=n,detail=dict(all_provider_debuffs_cleared=True)))
            if extended:
                rows[-1]['target_checkpoint_after'] = _checkpoint(targets)
                rows[-1]['passive_checkpoint_after'] = _passive_checkpoint(targets,zeal,tusk_counter)
            continue
        if extended and kind in ('zeal_gain','ally_zeal_gain','tusk_counter','direct_attack','basic_attack','tusk_attack','precision_attack'):
            if kind in ('zeal_gain','ally_zeal_gain'):
                _shape(e,common+('source_occurrence','zeal_after'))
                source = _id(e['source_occurrence'])
                if kind=='ally_zeal_gain':
                    if rank<2 or source not in external_positive:
                        raise ValueError('2돌 이상 선행 외부 실피해 필요')
                elif not (rank < 2 and source in basic_sources) and (source not in attack_sources or (rank>=2 and not attack_sources[source]['positive_damage'])):
                    raise ValueError('선행 액티브 공격 관측 필요')
                _unique(seen,('zeal_gain',source))
                after = _int(e['zeal_after'],0,zeal_cap,'호승심 이후')
                if after!=min(zeal_cap,zeal+1):
                    raise ValueError('호승심 연속성 불일치')
                detail = dict(source_occurrence=source,zeal_before=zeal,zeal_after=after,source_identity_confirmed=False)
                zeal = after
            elif kind=='tusk_counter':
                _shape(e,common+('source_occurrence','counter_after'))
                source = _id(e['source_occurrence'])
                if not leap or source not in counter_sources:
                    raise ValueError('선행 강산 주입 또는 사망 폭발 필요')
                _unique(seen,('counter',source))
                after = _int(e['counter_after'],0,99999,'터스크 기록 이후')
                if after!=min(99999,tusk_counter+1):
                    raise ValueError('터스크 기록 불일치')
                detail = dict(source_occurrence=source,counter_before=tusk_counter,counter_after=after)
                tusk_counter = after
            else:
                if kind=='precision_attack':
                    detail = _precision(e,module,allowed,rank,targets,seen,pending)
                    direct_total += sum(Fraction(h['exact_applied_damage']) for h in detail['observed_hits'])
                    attack_sources[n] = detail
                elif kind in ('direct_attack', 'basic_attack'):
                    _shape(e,common+('source_id','skill_id','hits'))
                    sid = _int(e['skill_id'],1,10**10,'스킬 ID')
                    valid = (10520101,) if kind == 'basic_attack' else (10520401,10520402,10520403,10520411,10520412,10520413,10520501,10520502,10520701,10520702,10520703)
                    if sid not in allowed or sid not in valid:
                        raise ValueError('현재 돌파 및 공격 종류에 맞는 스킬 필요')
                    source = _id(e['source_id'])
                    _unique(seen,('direct_attack',source))
                    if type(e['hits']) is not list or not 1<=len(e['hits'])<=64:
                        raise ValueError('직접 공격 명중 목록 필요')
                    if kind == 'basic_attack' and len(e['hits']) != 1:
                        raise ValueError('일반공격 단일 대상 필요')
                    detail = dict(source_id=source,skill_id=sid,observed_hits=[],source_identity_confirmed=False)
                    for h in e['hits']:
                        _shape(h,('target_id',)+loss_fields)
                        i = _id(h['target_id'])
                        _unique(seen,('direct_hit',source,i))
                        if i not in targets:
                            raise ValueError('초기 적 명단 필요')
                        v = targets[i]
                        receipt = dict(target_id=i,acid_stacks_before=v['acid'],toxic_active_before=v['toxic'],**_loss(h,v))
                        detail['observed_hits'].append(receipt)
                        direct_total += Fraction(receipt['exact_applied_damage'])
                        _death(i,v,n,pending)
                    detail['positive_damage'] = any(Fraction(h['exact_applied_damage'])>0 for h in detail['observed_hits'])
                    if kind == 'basic_attack':
                        basic_sources.add(n)
                    else:
                        attack_sources[n] = detail
                else:
                    if not leap:
                        raise ValueError('도약키 장착 필요')
                    _shape(e,common+('source_occurrence','child_skill_id','attack','counter_observed','candidates','hits'))
                    if type(e['hits']) is not list:
                        raise ValueError('터스크 명중 목록 필요')
                    for h in e['hits']:
                        _shape(h,('target_id','observed_basis')+loss_fields)
                    reduced = dict(e,hits=[{k:h[k] for k in ('target_id','observed_basis')} for h in e['hits']])
                    source = _id(e['source_occurrence'])
                    if source not in attack_sources or not attack_sources[source]['positive_damage']:
                        raise ValueError('터스크 선행 액티브 실피해 필요')
                    detail = _tusk_hit(reduced,tusk_counter,attack_sources,seen,{i for i,v in targets.items() if not v['hp']})
                    if any(c['target_id'] not in targets for c in e['candidates']):
                        raise ValueError('초기 적 명단 필요')
                    hit_map = {h['target_id']:h for h in e['hits']}
                    for h in detail['hits']:
                        i = h['target_id']
                        h.update(_loss(hit_map[i],targets[i]))
                        tusk_total += Fraction(h['exact_applied_damage'])
                        _death(i,targets[i],n,pending)
                detail['zeal_before'] = zeal
                detail['outgoing_acid_bonus_percent'] = zeal*5
                detail['outgoing_bonus_applied'] = False
            rows.append(dict(event=kind,occurrence=n,detail=detail,target_checkpoint_after=_checkpoint(targets),passive_checkpoint_after=_passive_checkpoint(targets,zeal,tusk_counter)))
            continue
        target = _id(e.get('target_id'))
        if target not in targets:
            raise ValueError('초기 적 명단에 없는 대상')
        row = targets[target]
        if kind!='burst' and not row['hp']:
            raise ValueError('사망한 대상의 신규 관측 불가')
        if kind=='toxic_grant':
            _shape(e,common+('target_id','buff_id','source_id'))
            if _int(e['buff_id'],1,10**10,'독성 침투 ID')!=buff:
                raise ValueError('돌파별 독성 침투 ID 불일치')
            _unique(seen,(kind,target,_id(e['source_id'])))
            row['toxic'] = True
            detail = dict(target_id=target,buff_id=buff,nominal_duration=2,source_identity_confirmed=False)
        elif kind=='remove':
            _shape(e,common+('target_id','effect','reason'))
            if e['effect']=='toxic' and row['toxic'] and e['reason'] in ('expired','purified'):
                row['toxic'] = False
            elif e['effect']=='acid' and row['acid'] and e['reason']=='expired':
                row['acid'] = 0
            else:
                raise ValueError('효과 제거 조건 불일치')
            detail = dict(target_id=target,effect=e['effect'],reason=e['reason'])
        elif extended and kind=='acid_grant':
            _shape(e,common+('target_id','source_occurrence','stacks_after'))
            source = _id(e['source_occurrence'])
            if source not in attack_sources or not any(h['target_id']==target and Fraction(h['exact_applied_damage'])>0 for h in attack_sources[source]['observed_hits']):
                raise ValueError('선행 액티브 실피해 필요')
            _unique(seen,('acid_grant',target,source))
            before = row['acid']
            after = _int(e['stacks_after'],0,cap,'강산 주입 이후')
            if after!=min(cap,before+(2 if rank>=2 else 1)):
                raise ValueError('강산 주입 연속성 불일치')
            row['acid'] = after
            detail = dict(target_id=target,source_occurrence=source,acid_before=before,acid_after=after)
        elif extended and kind=='acid_tick':
            _shape(e,common+('target_id','trigger','source_id','attack','stacks_observed','observed_basis')+loss_fields)
            source = _id(e['source_id'])
            trigger = e['trigger']
            if trigger not in ('action_end','fieldwide') or trigger=='fieldwide' and rank!=6:
                raise ValueError('강산 주입 발동 조건 오류')
            _unique(seen,('acid_tick',target,trigger,source))
            stacks = _int(e['stacks_observed'],1,cap,'강산 주입')
            if stacks!=row['acid']:
                raise ValueError('활성 강산 주입 스택 불일치')
            atk = _amount(e['attack'],'참조 공격력',True)
            observed = None if e['observed_basis'] is None else _amount(e['observed_basis'],'관측 기초값')
            detail = dict(target_id=target,trigger=trigger,source_id=source,stacks=stacks,zeal=zeal,
                          display_basis=_basis(atk,stacks*120,observed),
                          leap_display_candidate=_basis(atk,stacks*(120+10*zeal*leap),observed),
                          outgoing_acid_bonus_percent=zeal*5,outgoing_bonus_applied=False,source_identity_confirmed=False,
                          **_loss(e,row))
            tick_total += Fraction(detail['exact_applied_damage'])
            counter_sources.add(n)
            _death(target,row,n,pending)
        elif kind=='external_loss':
            _shape(e,common+('target_id',)+loss_fields)
            detail = dict(target_id=target,**_loss(e,row))
            if Fraction(detail['exact_applied_damage'])>0:
                external_positive.add(n)
            _death(target,row,n,pending)
        elif kind=='action_end':
            _shape(e,common+('target_id','action_id','acid_after','candidates','grants','candidate_list_complete'))
            if not row['toxic']:
                raise ValueError('독성 침투 활성 대상 필요')
            _unique(seen,(kind,target,_id(e['action_id'])))
            distances = _distances(e['candidates'],targets,target)
            complete = _bool(e['candidate_list_complete'])
            if complete and set(distances)!={i for i,v in targets.items() if v['hp']}:
                raise ValueError('전체 생존 후보 명단 불일치')
            eligible = {i for i,d in distances.items() if rank>=1 and i!=target and d<=radius and not targets[i]['toxic']}
            before = row['acid']
            after = _int(e['acid_after'],0,cap,'강산 주입 이후')
            if after!=min(cap,before+1):
                raise ValueError('행동 종료 강산 주입 불일치')
            row['acid'] = after
            grants = _grants(e['grants'],eligible,targets)
            detail = dict(target_id=target,acid_before=before,acid_after=after,eligible_ids=sorted(eligible),granted_ids=grants,
                          missing_grant_ids=sorted(eligible-set(grants)),candidate_list_declared_complete=complete,nominal_duration=2)
        elif kind=='burst':
            _shape(e,common+('target_id','source_id','trigger','skill_id','attack','candidates','hits','grants','parent_occurrence','candidate_list_complete','survival_grants'))
            trigger = e['trigger']
            parent = e['parent_occurrence']
            if trigger=='death':
                if row['hp'] or target not in pending or _id(parent)!=pending[target]:
                    raise ValueError('실제 사망 원인 발생 번호 불일치')
            elif trigger!='forced' or not row['hp'] or parent is not None:
                raise ValueError('생존 강제 발동 또는 사망 원인 필요')
            if not row['toxic']:
                raise ValueError('독성 침투 활성 대상 필요')
            distances = _distances(e['candidates'],targets,target)
            complete = _bool(e['candidate_list_complete'])
            if complete and set(distances)!=({i for i,v in targets.items() if v['hp']}|{target}):
                raise ValueError('전체 생존 후보 명단 불일치')
            eligible = {i for i,d in distances.items() if d<=radius and targets[i]['hp']}
            if type(e['hits']) is not list or len(e['hits'])>64:
                raise ValueError('폭발 피해 관측 목록 필요')
            hit_map = {}
            for h in e['hits']:
                _shape(h,('target_id','observed_basis')+loss_fields)
                i = _id(h['target_id'])
                if i not in eligible or i in hit_map:
                    raise ValueError('폭발 생존 범위 또는 중복 명중 오류')
                hit_map[i] = h
            old = {k:e[k] for k in common+('target_id','source_id','trigger','skill_id','attack','candidates')}
            old['hits'] = [{k:h[k] for k in ('target_id','observed_basis')} for h in e['hits']]
            detail = _burst(old,rank,allowed,{i for i,v in targets.items() if v['toxic']},seen)
            grants = _grants(e['grants'],eligible,targets)
            if trigger=='death':
                del pending[target]
                row['toxic'] = False
                counter_sources.add(n)
            for hit in detail['observed_hits']:
                i = hit['target_id']
                hit.update(_loss(hit_map[i],targets[i]))
                total += Fraction(hit['exact_applied_damage'])
                _death(i,targets[i],n,pending)
            survival = e['survival_grants']
            if type(survival) is not list or len(survival)>64:
                raise ValueError('생존 고유키 부여 목록 필요')
            survival = [_id(i) for i in survival]
            survivors = {h['target_id'] for h in detail['observed_hits'] if not h['killed'] and Fraction(h['exact_applied_damage'])>0}
            if len(set(survival))!=len(survival) or not set(survival)<=survivors or (survival and 205206 not in keys):
                raise ValueError('고유키 205206 생존 피해 조건 불일치')
            key_grants = []
            for i in sorted(survival):
                before = targets[i]['acid']
                targets[i]['acid'] = min(cap,before+1)
                key_grants.append(dict(target_id=i,stacks_before=before,stacks_after=targets[i]['acid']))
            detail.update(survival_key_grants=key_grants,parent_occurrence=parent,granted_ids=grants,missing_grant_ids=sorted(eligible-set(grants)),
                          eligible_ids=sorted(eligible),missing_hit_ids=sorted(eligible-set(hit_map)),candidate_list_declared_complete=complete,
                          pending_death_targets=sorted(pending),grant_before_damage_model=True)
        elif kind=='active_support':
            _shape(e,common+('target_id','source_id','skill_id','base_damage','observed_damage','confirmed_no_overlap'))
            sid = _int(e['skill_id'],1,10**10,'스킬 ID')
            if sid not in allowed or sid not in (10520401,10520402,10520403,10520411,10520412,10520413,10520501,10520502,10520701,10520702,10520703) or e['confirmed_no_overlap'] is not True:
                raise ValueError('액티브 공격 및 기존 피해 보정 제외 확인 필요')
            _unique(seen,(kind,target,_id(e['source_id'])))
            base = _amount(e['base_damage'],'지원 제외 피해')
            observed = _amount(e['observed_damage'],'관측 피해')
            bonus = 30 if rank>=5 and row['toxic'] else 0
            expected = base*(1+Fraction(bonus,100))
            detail = dict(target_id=target,skill_id=sid,nominal_bonus_percent=bonus,exact_candidate=str(expected),
                          exact_error=str(observed-expected),included_in_applied_damage=False)
        elif kind=='acid_key_support':
            _shape(e,common+('target_id','source_id','stability_broken','base_damage','observed_damage','confirmed_no_overlap'))
            if not row['acid'] or e['confirmed_no_overlap'] is not True:
                raise ValueError('활성 강산 주입 및 기존 보정 제외 확인 필요')
            _unique(seen,(kind,target,_id(e['source_id'])))
            broken = _bool(e['stability_broken'])
            bonus = 15 if 205203 in keys and broken else 0
            base = _amount(e['base_damage'],'지원 제외 피해')
            observed = _amount(e['observed_damage'],'관측 피해')
            expected = base*(1+Fraction(bonus,100))
            detail = dict(target_id=target,acid_stacks=row['acid'],nominal_bonus_percent=bonus,exact_candidate=str(expected),
                          exact_error=str(observed-expected),included_in_applied_damage=False)
        else:
            raise ValueError('검토되지 않은 독성 침투 관측')
        rows.append(dict(event=kind,occurrence=n,detail=detail))
        if extended:
            rows[-1]['target_checkpoint_after'] = _checkpoint(targets)
            rows[-1]['passive_checkpoint_after'] = _passive_checkpoint(targets,zeal,tusk_counter)
    result = dict(events=rows,targets={i:dict(hp=str(v['hp']),shield=str(v['shield']),acid_stacks=v['acid'],toxic_active=v['toxic']) for i,v in targets.items()},
                pending_deaths=pending,exact_observed_burst_applied_total=str(total),provider_alive=alive,
                all_observed_deaths_resolved=not pending and not cancelled,cancelled_pending_deaths=cancelled,automatic_activation=False,damage_scoring=False,final_damage_formula_confirmed=False)
    if extended:
        result.update(final_zeal=zeal,final_tusk_counter=tusk_counter,
                      exact_direct_applied_total=str(direct_total),exact_acid_tick_applied_total=str(tick_total),
                      exact_tusk_applied_total=str(tusk_total),exact_own_observed_applied_total=str(total+direct_total+tick_total+tusk_total),
                      automatic_passive_activation=False)
    return result
