"""Explicit ally attack receipts for the Klukai shared observation clock.

Only reviewed skill paths are admitted. No range, trigger execution or full
battle coverage is inferred from a positive receipt.
"""
from fractions import Fraction

from .profile import _rank_catalog
from .peritya_support import ENHANCED, attack_candidate, prepare_peritya
from .mechty_attacks import prepare_mechty, mechty_kind, mechty_candidate, fixed_links
from .receipts import _bool, _int, _shape


# Peritya support is PHYSICAL even though the doll's active skills are acid.
ACID_ACTIVE = {1021: (10210401,10210402,10210403,10210501,10210502),
               1051: (10510501,10510502)}


def ally_attack_links(scenario, roster, provider, chain, cycle, turns):
    enabled = 'ally_attacks' in scenario
    items = scenario.get('ally_attacks', [])
    if type(items) is not list or len(items)>64:
        raise ValueError('아군 공격 관측 목록 필요')
    configs = prepare_peritya(scenario, roster)
    mechty = prepare_mechty(scenario, roster)
    if (configs or mechty) and not enabled:
        raise ValueError('페리티아 관측에 아군 공격 목록 필요')
    rows = {r['occurrence']:r for r in chain['events']}
    grades, _ = _rank_catalog()
    losses, anchors, used_support, support_counts = {}, {}, set(), {}
    previous = 0
    for item in items:
        _shape(item, ('unit_id','skill_id','loss_occurrences','hit_list_complete','trigger_occurrence'))
        unit = _int(item['unit_id'],1,1000000,'아군 ID')
        sid = _int(item['skill_id'],1,10**10,'아군 스킬 ID')
        if unit==provider or unit not in roster:
            raise ValueError('클루카이 외 명단 아군 필요')
        doll, rank = roster[unit]['doll_id'],roster[unit]['rank']
        allowed = {r['skill_id'] for r in grades[doll,rank]}
        config = configs.get(unit)
        mconfig = mechty.get(unit)
        mkind = mechty_kind(mconfig,sid,rank) if mconfig is not None else None
        enhanced = doll==1021 and sid==ENHANCED and config is not None and config['leap']
        support = doll==1021 and (sid==(102108031 if rank==6 else 102108011) or enhanced)
        variant = False
        if config is not None:
            keys = config['keys']
            variant = ((202106 in keys and sid in (10210511,10210512) and sid-10 in allowed) or
                       (202104 in keys and sid in (10210711,10210712) and sid-10 in allowed) or
                       (sid in (10210701,10210702) and sid in allowed and 202104 not in keys))
            if (202106 in keys and sid in (10210501,10210502)) or (202104 in keys and sid in (10210701,10210702)):
                raise ValueError('장착 고유키의 변형 스킬 필요')
        if mkind is None and not support and not variant and (sid not in ACID_ACTIVE.get(doll,()) or sid not in allowed):
            raise ValueError('검토된 돌파별 아군 공격 필요')
        numbers = item['loss_occurrences']
        if type(numbers) is not list or not 1<=len(numbers)<=64:
            raise ValueError('아군 피해 원장 참조 필요')
        numbers = [_int(n,1,1000000,'피해 발생 번호') for n in numbers]
        if numbers!=sorted(set(numbers)) or numbers[0]<=previous or any(n not in rows or rows[n]['event']!='external_loss' for n in numbers):
            raise ValueError('아군 피해 출처 중복 또는 순서 오류')
        previous = anchor = numbers[-1]
        turn = turns[anchor]
        details = [rows[n]['detail'] for n in numbers]
        if any(turns[n]!=turn for n in numbers) or len({d['target_id'] for d in details})!=len(details):
            raise ValueError('동일 턴 고유 명중 대상 필요')
        complete = _bool(item['hit_list_complete'])
        trigger = item['trigger_occurrence']
        if support:
            trigger = _int(trigger,1,numbers[0]-1,'지원 원인 발생 번호')
            # Only reviewed area hits, not arbitrary losses, can anchor support.
            target = details[0]['target_id']
            if enhanced:
                snapshot = config['attacks'].get(anchor)
                if snapshot is None:
                    raise ValueError('도약 지원 관측 필요')
                target = _int(snapshot['primary_target_id'],1,1000000,'지원 주 대상')
            candidates = []
            if trigger in rows and rows[trigger]['event']=='precision_attack':
                candidates = [h for h in rows[trigger]['detail']['observed_hits'] if h['phase']=='secondary']
            elif trigger in rows and rows[trigger]['event']=='direct_attack' and rows[trigger]['detail']['skill_id'] in (10520401,10520402,10520403,10520411,10520412,10520413):
                candidates = rows[trigger]['detail']['observed_hits']
            elif trigger in losses and losses[trigger]['attack_kind']=='active_area' and losses[trigger]['unit_id']!=unit:
                candidates = [rows[trigger]['detail']]
            if (not enhanced and len(numbers)!=1) or not complete or turns.get(trigger)!=turn or not any(h['target_id']==target and Fraction(h['exact_applied_damage'])>0 for h in candidates):
                raise ValueError('지원 공격의 동일 대상 선행 범위 실피해 필요')
            key = (unit,trigger,target)
            count_key = (unit,turn)
            if key in used_support or support_counts.get(count_key,0)>=(10 if rank==6 else 6):
                raise ValueError('지원 공격 중복 또는 턴 상한')
            used_support.add(key)
            support_counts[count_key] = support_counts.get(count_key,0)+1
        elif trigger is not None:
            raise ValueError('액티브 공격에 지원 원인 입력 불가')
        link = dict(unit_id=unit,skill_id=sid,element='physical' if (support and not enhanced) or sid in (10210701,10210702,10210711,10210712,10510101) else 'acid',
                    attack_kind='support' if support else mkind or 'active_area',anchor_occurrence=anchor,
                    loss_occurrences=numbers,trigger_occurrence=trigger,hit_list_complete=complete,
                    positive_damage=any(Fraction(d['exact_applied_damage'])>0 for d in details),
                    automatic_trigger_confirmed=False)
        if config is not None:
            link['peritya_candidate'] = attack_candidate(config,link,details,rank,support_counts.get((unit,turn),0))
        if mconfig is not None:
            link['mechty_candidate'] = mechty_candidate(mconfig,link,details,rank,anchors,turns)
        anchors[anchor] = link
        for n in numbers:
            losses[n] = link
    for unit, config in configs.items():
        if set(config['attacks'])!={n for n,a in anchors.items() if a['unit_id']==unit}:
            raise ValueError('페리티아 공격 관측 출처 불일치')
    for unit, config in mechty.items():
        if set(config['attacks'])!={n for n,a in anchors.items() if a['unit_id']==unit}:
            raise ValueError('미슈티 공격 관측 출처 불일치')
    fixed, fixed_incomplete = fixed_links(anchors,losses,rows,turns)
    effects = []
    for row in chain['events']+cycle:
        kind, d, n = row['event'],row['detail'],row['occurrence']
        trigger = d.get('event') if kind=='resource' else kind
        if trigger not in ('ally_zeal_gain','ally_acid_damage','ally_support_attack'):
            continue
        # Legacy resource-only observations keep their previous unverified status.
        if not enabled and trigger!='ally_zeal_gain':
            continue
        source = d['source_occurrence'] if trigger=='ally_zeal_gain' else d['source_id']
        link = anchors.get(source)
        if not link or source>=n or turns[source]!=turns[n] or Fraction(rows[source]['detail']['exact_applied_damage'])<=0:
            raise ValueError('동일 턴 선행 아군 실피해 원인 필요')
        if (trigger=='ally_support_attack' and link['attack_kind']!='support') or (trigger!='ally_support_attack' and link['element']!='acid'):
            raise ValueError('아군 효과의 공격 종류/속성 불일치')
        effects.append(dict(occurrence=n,source_occurrence=source,trigger=trigger,source_identity_confirmed=True,
                            unit_id=link['unit_id'],skill_id=link['skill_id']))
    return dict(enabled=enabled,losses=losses,attacks=list(anchors.values()),effects=sorted(effects,key=lambda e:e['occurrence']),fixed=fixed,fixed_incomplete=fixed_incomplete)
