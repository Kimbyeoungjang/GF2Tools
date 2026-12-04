"""Alva's reviewed Echo and direct attacks, with explicit observed state only."""
from decimal import Decimal, localcontext
from fractions import Fraction
from .receipts import _shape, _int, _bool
from .makiatto_alva import damage_observation
from ..combat_scenarios import _panel, _hit, _EFFECTS
from ..combat_formula_research import _number


def _models(panel, source, coefficients, damage):
    _shape(source['effects'], _EFFECTS)
    if _number(source['effects']['fixed_damage'], '고정 피해') != 0:
        raise ValueError('별도 고정 피해 제외 필요')
    result = {}
    with localcontext() as ctx:
        ctx.prec = 256
        for label, coefficient, stability in coefficients:
            hit = _hit(panel, dict(target_defense=source['target_defense'], weakness_count=source['weakness_count'],
                                   cover_multiplier=source['cover_multiplier'], skill_multiplier=Decimal(coefficient)/1000), source['effects'])
            crit = damage['critical_observed']
            result[label] = dict(coefficient_permille=coefficient, nominal_stability_damage=stability, damage=hit,
                                 exact_signed_error=None if crit is None else str(Fraction(damage['observed_damage_offered'])-Fraction(hit['critical_hit' if crit else 'normal_hit'])))
    return result


def echo_observations(module, allowed, state, rank, *, tracked_stacks=None, stack_cap=None):
    _shape(state, ('skill_id','provider_id','points_before','spent_points','points_after_spend','point_cap',
                   'isolated_spend_observed','raw_potential_operand','panel','tile','summon','stack_transition','hits'))
    sid = _int(state['skill_id'],1,10**10,'서리의 메아리')
    expected = 10650701 if rank == 0 else 10650702 if rank < 5 else 10650703
    if sid != expected or sid not in allowed:
        raise ValueError('현재 돌파의 서리의 메아리 필요')
    provider = _int(state['provider_id'],1,1000000,'앨바')
    cap = _int(state['point_cap'],1,1000,'지수 상한')
    before = _int(state['points_before'],1,cap,'시전 전 지수')
    spent = _int(state['spent_points'],1,before,'소비 지수')
    if _int(state['points_after_spend'],0,before,'소비 후 지수') != 0 or spent != before or not _bool(state['isolated_spend_observed']):
        raise ValueError('전체 지수 소비 분리 관측 필요')
    raw = state['raw_potential_operand']
    if raw is not None:
        raw = _int(raw,0,1000,'원시 피연산자')
    tile = state['tile']
    _shape(tile, ('tile_id','distance','empty_observed'))
    tile_id = _int(tile['tile_id'],1,10**9,'타일 ID')
    _int(tile['distance'],0,8,'시전자와 타일 거리')
    if not _bool(tile['empty_observed']):
        raise ValueError('빈 타일 관측 필요')
    summon = state['summon']
    _shape(summon, ('instance_id','summon_id','tile_id','nominal_duration'))
    summon_id = 10650701 if rank < 5 else 10650703
    instance = _int(summon['instance_id'],1,10**9,'소환 인스턴스')
    if (_int(summon['summon_id'],1,10**10,'소환물') != summon_id or _int(summon['tile_id'],1,10**9,'소환 타일') != tile_id
            or _int(summon['nominal_duration'],1,99,'명목 지속') != 3):
        raise ValueError('돌파별 소환물과 타일 관측 필요')
    transition = state['stack_transition']
    _shape(transition, ('before','after','points_after','isolated_observed'))
    limit = 3 if tracked_stacks is None else stack_cap
    stacks = _int(transition['before'],0,limit,'시전 전 스택')
    after = _int(transition['after'],0,limit,'시전 후 스택')
    if tracked_stacks is not None and stacks != tracked_stacks:
        raise ValueError('전용 스택 원장과 서리의 메아리 관측 불일치')
    points = _int(transition['points_after'],0,cap,'후속 지수')
    # Above three stacks, retain both possible trigger conditions until observed.
    allowed_afters = {stacks-3} if stacks == 3 else {stacks, stacks-3} if stacks > 3 else {stacks}
    if not _bool(transition['isolated_observed']) or after not in allowed_afters:
        raise ValueError('분리된 3스택 소비 관측 필요')
    consumed = stacks-after == 3
    nominal_gain = 6 if rank >= 1 and consumed else 0
    if not nominal_gain and points != 0:
        raise ValueError('후속 지수 회복 조건 불충족')
    panel = _panel(state['panel'])
    hits = state['hits']
    if not isinstance(hits,list) or len(hits)>64:
        raise ValueError('0~64개 대상 관측 필요')
    _, _, rate, stability, coefficient_id, stability_id, _ = module.SKILL_TERMS[sid]
    coefficients = [('displayed_spend',rate*spent,stability*spent)]
    if raw is not None:
        coefficients.append(('raw_operand',rate*(raw+1),raw+1))
    seen, rows = set(), []
    for i, hit in enumerate(hits,1):
        _shape(hit, ('target_id','distance','target_defense','weakness_count','cover_multiplier','effects','damage'))
        target = _int(hit['target_id'],1,1000000,'적 ID')
        if target == provider or target in seen:
            raise ValueError('중복 또는 아군 대상')
        seen.add(target)
        distance = _int(hit['distance'],0,4,'타일 기준 공격 거리')
        damage = damage_observation(hit['damage'])
        rows.append(dict(hit_index=i,attack=dict(skill_id=sid,target_id=target,distance=distance,spent_points=spent,
                         raw_potential_operand=raw,models=_models(panel,hit,coefficients,damage),damage_observation=damage)))
    return dict(skill_id=sid,provider_id=provider,spent_points=spent,points_before=before,points_after_spend=0,
                points_after=points,raw_potential_operand=raw,coefficient_formula_id=coefficient_id,stability_formula_id=stability_id,
                tile_id=tile_id,summon_id=summon_id,summon_instance_id=instance,nominal_duration=3,
                stack_transition=dict(before=stacks,after=after,nominal_gain=nominal_gain,nominal_points_after=min(cap,nominal_gain),
                                      observed_minus_nominal=points-min(cap,nominal_gain),raw_callback_candidate_id=(106507112 if rank==0 else 106507122) if consumed else None),
                hit_count=len(rows),hits=rows,automatic_activation=False,damage_scoring=False)


def direct_attack_observations(module, allowed, state, rank):
    _shape(state, ('skill_id','provider_id','target_id','distance','panel','target_defense','weakness_count','cover_multiplier','effects','damage'))
    sid = _int(state['skill_id'],1,10**10,'앨바 공격')
    if sid not in (10650101,10650501 if rank<4 else 10650502) or sid not in allowed or sid not in module.DIRECT_RECEIPTS:
        raise ValueError('현재 돌파의 일반 또는 액티브 공격 필요')
    provider = _int(state['provider_id'],1,1000000,'앨바')
    target = _int(state['target_id'],1,1000000,'적 ID')
    if provider == target:
        raise ValueError('아군 공격 불가')
    distance = _int(state['distance'],0,8,'관측 거리')
    normal = sid == 10650101
    coefficient = 800 if normal else 1000
    damage = damage_observation(state['damage'])
    return dict(skill_id=sid,provider_id=provider,target_id=target,distance=distance,element='physical' if normal else 'ice',
                models=_models(_panel(state['panel']),state,[('displayed_spend',coefficient,2)],damage),damage_observation=damage,
                nominal_self_buff_id=None if normal else sid,nominal_self_buff_duration=None if normal else 3,
                automatic_activation=False,damage_scoring=False)
