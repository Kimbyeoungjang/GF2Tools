"""Springfield overheal candidates; explicit isolated receipts, never automatic healing."""
from fractions import Fraction

from ..combat_formula_research import _number
from .receipts import _int, _shape


def _amount(value, label, positive=False):
    n = Fraction(_number(value, label))
    if n < 0 or (positive and n == 0):
        raise ValueError(f'{label}: 능력치 범위 오류')
    return n


def _candidate(value, actual):
    return dict(exact_percent=str(value), exact_signed_error=None if actual is None else str(actual-value))


def overflow_observations(module, allowed, state, rank):
    """Observe one uninterrupted buff instance, with explicit heal and record operands.

    HP changes between isolated heals can have other causes. Only the supplied
    overflow record is continuous. Neither a raw record nor the attack operand
    is silently derived from an effective panel or previous heal.
    """
    _shape(state, ('skill_id','buff_id','provider_id','recipient_id','instance_id','events'))
    sid = _int(state['skill_id'],1,10**10,'스킬 ID')
    expected = 10470701 if rank == 0 else 10470702
    if sid != expected or sid not in allowed:
        raise ValueError('현재 돌파의 어디든지 보듬길 필요')
    bid, effect_id, heal_rate, cap = module.OVERFLOW_OBSERVATIONS[sid]
    if _int(state['buff_id'],1,10**10,'버프 ID') != bid:
        raise ValueError('돌파별 넘치는 보살핌 버프 불일치')
    for key in ('provider_id','recipient_id','instance_id'):
        _int(state[key],1,1000000,key)
    events = state['events']
    if not isinstance(events,list) or not 1 <= len(events) <= 64:
        raise ValueError('분리된 회복 관측 1~64개 필요')
    previous, last, rows = 0, None, []
    for e in events:
        _shape(e, ('occurrence','trigger','isolated_heal_observed','effective_healer_attack','hp_before','hp_after',
                   'max_hp','heal_offered','record_before','record_after','display_attack_basis',
                   'raw_attack_operand','raw_record_operand','observed_bonus_percent'))
        previous = _int(e['occurrence'],previous+1,1000000,'발생 번호')
        if e['trigger'] not in ('after_normal_attack','after_skill','after_dealing_damage','after_receiving_damage','action_end') or e['isolated_heal_observed'] is not True:
            raise ValueError('넘치는 보살핌 분리 회복 관측 필요')
        attack = _amount(e['effective_healer_attack'],'회복 공격력',True)
        maximum = _amount(e['max_hp'],'최대 체력',True)
        before = _amount(e['hp_before'],'회복 전 체력',True)
        after = _amount(e['hp_after'],'회복 후 체력',True)
        offered = _amount(e['heal_offered'],'상한 전 회복량')
        if before > maximum or after != min(maximum,before+offered):
            raise ValueError('분리 회복 전후 체력 불일치')
        overflow = offered-(after-before)
        rb = _amount(e['record_before'],'기록 전 초과량')
        ra = _amount(e['record_after'],'기록 후 초과량')
        if (last is not None and rb != last) or ra < rb:
            raise ValueError('동일 버프 인스턴스 초과량 기록 불연속')
        last = ra
        display_attack = _amount(e['display_attack_basis'],'표시 공격력 기준',True)
        actual = None if e['observed_bonus_percent'] is None else _amount(e['observed_bonus_percent'],'관측 탁류 피해 증가')
        # One percentage point per 1.5% of the supplied attack basis.
        display = ra / (display_attack*Fraction(15,1000))
        models = dict(display_continuous=_candidate(min(cap,display),actual),
                      display_whole_steps=_candidate(min(cap,display.numerator//display.denominator),actual))
        if (e['raw_attack_operand'] is None) != (e['raw_record_operand'] is None):
            raise ValueError('원시 공격력·기록 피연산자는 함께 필요')
        if e['raw_attack_operand'] is not None:
            a = _amount(e['raw_attack_operand'],'원시 공격력',True)
            record = _amount(e['raw_record_operand'],'원시 기록')
            # CalculateData returns permille: divide by ten to compare percent.
            models['raw_formula'] = _candidate(min(cap,100*record/(a*Fraction(3,2))),actual)
        nominal = attack*Fraction(heal_rate,1000)
        rows.append(dict(occurrence=previous,trigger=e['trigger'],exact_hp_recovered=str(after-before),
                         exact_heal_overflow=str(overflow),exact_nominal_heal=str(nominal),
                         exact_heal_offered_minus_nominal=str(offered-nominal),exact_record_before=str(rb),
                         exact_record_after=str(ra),exact_record_change_minus_overflow=str(ra-rb-overflow),
                         exact_observed_bonus_percent=None if actual is None else str(actual),models=models))
    return dict(skill_id=sid,buff_id=bid,provider_id=state['provider_id'],recipient_id=state['recipient_id'],
                instance_id=state['instance_id'],effect_buff_id=effect_id,formula_id=bid,
                nominal_heal_permille=heal_rate,bonus_cap_percent=cap,nominal_duration=2,
                observations=rows,record_operand_mapping_confirmed=False,rounding_confirmed=False,
                automatic_activation=False,damage_scoring=False)
