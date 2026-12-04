"""Optional, explicitly anchored special-damage receipts for schedule research.

Nominal bases are not predictions of actual damage. No trigger inference or
implicit reuse of direct-hit multipliers is performed here.
"""
from collections import defaultdict
from fractions import Fraction
from copy import deepcopy

from . import sentinel_klukai
from .klukai_acid import acid_observations
from .klukai_extensions import _tusk_hit
from .receipts import _bool, _int, _shape
from .profile import _rank_catalog
from .acid_element_context import ACID_SKILLS
from .springfield_overflow import _amount


def compile_special_schedule(config, replays, members, mapping, round_count):
    _shape(config, ('declared_complete', 'variants') + (('lifecycle',) if 'lifecycle' in config else ()))
    lifecycle = _bool(config.get('lifecycle',False))
    complete = _bool(config['declared_complete'])
    rows = config['variants']
    if type(rows) is not list or len(rows) != len(replays):
        raise ValueError('조합별 특수 피해 계획 필요')
    indexed = {}
    for row in rows:
        _shape(row, ('variant_id', 'events'))
        vid = row['variant_id']
        if type(vid) is not str or vid not in replays or vid in indexed:
            raise ValueError('특수 피해 조합 중복 또는 미등록')
        indexed[vid] = row['events']
    variants = []
    for vid in replays:
        replay = replays[vid]
        roster = members[vid]
        hits = [m for m in mapping if m['variant_id']==vid]
        variants.append(_variant(vid, indexed[vid], replay, roster, hits, round_count, lifecycle))
    matched = all(v['signature']==variants[0]['signature'] for v in variants)
    return dict(scope='declared_special_damage_nominal_bases_only', declared_complete=complete,
                matched_special_schedule=matched, variants=variants,
                all_bases_available=complete and matched and all(v['complete'] for v in variants),
                final_damage_formula_confirmed=False, automatic_activation=False,
                damage_scoring=False)


def _acid_ledger(chain, roster, lifecycle):
    member = roster[1052]
    rank = member['rank']
    allowed = {r['skill_id'] for r in _rank_catalog()[0][1052,rank]}
    keys = [k for k in member.get('loadout',{}).get('other_key_ids',[]) if k in (*range(205201,205207),921052)]
    state = dict(keys=keys,events=chain)
    if lifecycle:
        state['lifecycle'] = True
    return acid_observations(sentinel_klukai,allowed,state,rank)


def _variant(vid, events, replay, roster, hits, round_count, lifecycle=False):
    if type(events) is not list or len(events)>64:
        raise ValueError('특수 피해 이벤트 0~64개 필요')
    actions = {(a['turn'],a['action_index']):a for a in replay['actions']}
    slots = defaultdict(set)
    for hit in hits:
        if hit['hit_source']=='declared_cast' and hit['cast_executed_under_rules']:
            slots[hit['turn'],hit['action_index']].add(hit['target_id'])
    chain = []
    acid_kinds = ('acid_grant','acid_tick','toxic_grant','toxic_burst','remove','provider_death')
    if lifecycle:
        acid_kinds += ('target_action_end','duration_step')
    preview = {}
    if lifecycle:
        for row in events:
            _shape(row,('turn','after_action','receipt'))
            if not isinstance(row['receipt'],dict):
                raise ValueError('특수 피해 이벤트 형식 오류')
        planned = [r['receipt'] for r in events if r['receipt'].get('event') in acid_kinds]
        if planned:
            if 1052 not in roster:
                raise ValueError('클루카이 필요')
            preview = {r['occurrence']:r['detail'] for r in _acid_ledger(planned,roster,True)['events']}
    anchors = {}
    output = []
    signatures = []
    fixed_seen = set()
    dead = {}
    last = (0,0,0)
    counter = None
    auto_counter = False
    counter_transitions = []
    counter_sources = set()
    used_counter_sources = set()
    tusk_casts = set()
    grenade_casts = {}
    legacy_special = set()
    provider_alive = True
    leap_keys = {did:set(m.get('loadout',{}).get('other_key_ids',[])) for did,m in roster.items()}
    for row in events:
        _shape(row, ('turn','after_action','receipt'))
        turn = _int(row['turn'],1,round_count,'특수 피해 턴')
        after = _int(row['after_action'],0,12,'특수 피해 행동')
        e = deepcopy(row['receipt'])
        if not isinstance(e,dict):
            raise ValueError('특수 피해 이벤트 형식 오류')
        occurrence = _int(e.get('occurrence'),last[2]+1,1000000,'특수 피해 발생 번호')
        key = turn,after
        if key<last[:2] or (after and key not in actions) or (not after and turn not in {r['turn'] for r in replay['round_boundaries']}):
            raise ValueError('실행된 시간축의 특수 피해 순서 필요')
        last = turn,after,occurrence
        kind = e.get('event')
        if e.get('isolated_observed') is not True:
            raise ValueError('명시적 분리 발동 조건 필요')
        common = ('event','occurrence','isolated_observed')
        if kind in ('mechty_fixed','mechty_leap','tusk') and e.get('target_id') in dead:
            raise ValueError('사망 대상 특수 피해 금지')
        # Explicit research rules; never infer execution from a dictionary entry.
        if kind in ('tusk_initial','tusk_counter','tusk_cast'):
            if not provider_alive or 921052 not in leap_keys.get(1052,set()):
                raise ValueError('생존 클루카이 도약키 필요')
            if kind=='tusk_initial':
                _shape(e,common+('counter',)+ (('auto_counter',) if 'auto_counter' in e else ()))
                if counter is not None or key!=(1,0):
                    raise ValueError('터스크 초기 기록은 첫 턴 시작에 한 번만 필요')
                counter = _int(e['counter'],0,99999,'터스크 초기 기록')
                auto_counter = _bool(e.get('auto_counter',False))
            elif kind=='tusk_counter':
                _shape(e,common+('source_occurrence','counter_after'))
                source = _int(e['source_occurrence'],1,occurrence-1,'터스크 기록 원인')
                if auto_counter or counter is None or source not in counter_sources or source in used_counter_sources:
                    raise ValueError('터스크 기록 초기값 및 선행 강산 틱/사망 폭발 필요')
                expected = min(99999,counter+1)
                if _int(e['counter_after'],0,99999,'터스크 기록')!=expected:
                    raise ValueError('터스크 기록 불연속')
                used_counter_sources.add(source)
                counter_transitions.append(dict(source_occurrence=source,counter_before=counter,counter_after=expected,automatic=False))
                counter = expected
            else:
                _shape(e,common+('child_skill_id','counter_observed','attack','candidates','hits'))
                action = actions.get(key,{})
                if (counter is None or counter_sources-used_counter_sources or key in tusk_casts or (key,'tusk') in legacy_special or
                        action.get('doll_id')!=1052 or action.get('resolved_skill_id')==10520101 or not slots[key]):
                    raise ValueError('터스크 선행 액티브 공격 및 누적 기록 필요')
                if type(e['hits']) is not list or any(not isinstance(h,dict) or h.get('observed_basis') is not None for h in e['hits']):
                    raise ValueError('터스크 계획에 실측 피해 입력 금지')
                # Use the already reviewed nearest-target and coefficient validator.
                receipt = dict(e,event='tusk_attack',source_occurrence=occurrence)
                detail = _tusk_hit(receipt,counter,{occurrence},set(),set(dead))
                tusk_casts.add(key)
                for h in detail['hits']:
                    output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,
                        target_id=h['target_id'],exact_nominal_basis=h['exact_basis'],
                        source_skill_id=detail['child_skill_id'],counter=counter))
        elif kind=='mechty_leap_cast':
            _shape(e,common+('attack_index','attack_variant','sweet_sleep_stacks','attack','target_ids'))
            if (921051 not in leap_keys.get(1051,set()) or actions.get(key,{}).get('doll_id')!=1051
                    or (key,'mechty_leap') in legacy_special):
                raise ValueError('미슈티 도약키 및 선행 행동 필요')
            cap = 2 if roster[1051]['rank']<3 else 3
            stacks = _int(e['sweet_sleep_stacks'],1,cap,'꿀잠 세트 스택')
            index = _int(e['attack_index'],1,stacks,'잠꼬대 유탄 공격 순번')
            variant = e['attack_variant']
            previous = grenade_casts.get(key)
            if variant=='alternate' and previous is not None:
                variant = 'dream_burst' if previous[2]=='basic' else 'basic'
            if variant not in ('basic','dream_burst') or (previous is None and index!=1) or (previous is not None and
                    (index!=previous[0]+1 or stacks!=previous[1] or variant==previous[2])):
                raise ValueError('잠꼬대 유탄 교대 공격 순서 또는 스택 불일치')
            targets = e['target_ids']
            if type(targets) is not list or not 1<=len(targets)<=64:
                raise ValueError('잠꼬대 유탄 대상 목록 필요')
            targets = [_int(t,1,1000000,'잠꼬대 유탄 대상') for t in targets]
            if len(set(targets))!=len(targets) or set(targets)&set(dead) or (variant=='basic' and len(targets)!=1):
                raise ValueError('잠꼬대 유탄 중복/사망/일반공격 대상 오류')
            attack = _amount(e['attack'],'잠꼬대 유탄 공격력',True)
            grenade_casts[key] = (index,stacks,variant)
            for target in targets:
                output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=target,
                    exact_nominal_basis=str(attack*Fraction(13,10)),attack_variant=variant,
                    attack_index=index,display_reference_id=900244,runtime_skill_id_confirmed=False))
        # Separate explicit unresolved hits from the reviewed Klukai ledger.
        elif kind in ('mechty_fixed','mechty_leap','tusk'):
            _shape(e, common+('target_id','attack'))
            if (kind=='tusk' and key in tusk_casts) or (kind=='mechty_leap' and key in grenade_casts):
                raise ValueError('동일 행동의 미해결 및 계산 특수 피해 중복 금지')
            legacy_special.add((key,kind))
            target = _int(e['target_id'],1,1000000,'특수 피해 대상')
            actor = 1052 if kind=='tusk' else 1051
            if actor not in roster or (kind=='mechty_fixed' and
                    (not after or actions[key]['doll_id']!=1051 or
                     actions[key]['resolved_skill_id'] not in (10510502,10510512) or
                     roster[1051]['rank']<4 or not actions[key]['nominal_state']['mechty_dream_remaining'] or
                     target not in slots[key])):
                raise ValueError('특수 피해 인형 또는 고정 피해 원인 불일치')
            identity = key,kind,target
            if kind=='mechty_fixed' and identity in fixed_seen:
                raise ValueError('고정 피해 중복')
            fixed_seen.add(identity)
            attack = None if e['attack'] is None else _amount(e['attack'],'특수 피해 공격력',True)
            basis = attack/2 if kind=='mechty_fixed' and attack is not None else None
            output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=target,
                               exact_nominal_basis=None if basis is None else str(basis)))
        else:
            if 1052 not in roster or kind not in acid_kinds:
                raise ValueError('검토된 클루카이 특수 피해 이벤트 필요')
            if kind=='acid_grant' and e.get('trigger') in ('own_active_damage','ally_acid_damage'):
                action = actions.get(key, {})
                target = e.get('target_id')
                own = action.get('doll_id')==1052 and action.get('resolved_skill_id')!=10520101 and target in slots[key]
                ally = any(h['turn']==turn and h['action_index']==after and h['doll_id']!=1052 and
                           h['skill_id'] in ACID_SKILLS and h['target_id']==target for h in hits)
                if not (own if e['trigger']=='own_active_damage' else ally):
                    raise ValueError('강산 주입 선행 공격 불일치')
            if kind=='acid_tick' and e.get('raw_operands') is not None:
                raise ValueError('스케줄에서는 표시 계수만 비교')
            if kind=='toxic_burst':
                if e.get('trigger')=='forced' and (not after or actions[key]['doll_id']!=1052 or
                        actions[key]['resolved_skill_id']!=e.get('skill_id')):
                    raise ValueError('독성 침투 강제 폭발의 실행 스킬 불일치')
                if type(e.get('hits')) is not list:
                    raise ValueError('폭발 대상 목록 필요')
                if any(isinstance(h,dict) and h.get('target_id') in dead for h in e['hits']):
                    raise ValueError('사망 대상 폭발 피해 금지')
                if e.get('trigger')=='death':
                    target = _int(e.get('target_id'),1,1000000,'사망 대상')
                    if any(isinstance(h,dict) and h.get('target_id')==target for h in e['hits']):
                        raise ValueError('사망 중심 자체의 피해 합산 금지')
                    dead[target] = key
                if any(h.get('observed_basis') is not None for h in e['hits'] if isinstance(h,dict)):
                    raise ValueError('계획에 실측 피해 입력 금지')
            if kind=='acid_tick' and e.get('observed_basis') is not None:
                raise ValueError('계획에 실측 피해 입력 금지')
            chain.append(e)
            anchors[occurrence] = key
            if kind=='provider_death':
                provider_alive = False
            if (kind=='acid_tick' or (kind=='toxic_burst' and e.get('trigger')=='death') or
                    (kind=='target_action_end' and preview[occurrence]['tick_stacks'])):
                counter_sources.add(occurrence)
                if auto_counter:
                    next_counter = min(99999,counter+1)
                    counter_transitions.append(dict(source_occurrence=occurrence,counter_before=counter,counter_after=next_counter,automatic=True))
                    counter = next_counter
                    used_counter_sources.add(occurrence)
        signature = deepcopy(e)
        signature.pop('attack',None)
        signatures.append(dict(turn=turn,after_action=after,receipt=signature))
    if any(h['target_id'] in dead and (h['turn'],h['action_index'])>dead[h['target_id']] for h in hits):
        raise ValueError('사망 대상 후속 타격 금지')
    ledger = None
    if chain:
        ledger = _acid_ledger(chain,roster,lifecycle)
        for entry in ledger['events']:
            d = entry['detail']
            occurrence = entry['occurrence']
            turn,after = anchors[occurrence]
            kind = entry['event']
            if kind=='acid_tick':
                output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=d['target_id'],
                                   exact_nominal_basis=d['models']['display']['exact_basis']))
            if kind=='target_action_end' and d['tick_model'] is not None:
                output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=d['target_id'],
                                   exact_nominal_basis=d['tick_model']['exact_basis']))
            if kind=='toxic_burst':
                for h in d['observed_hits']:
                    output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=h['target_id'],
                                       exact_nominal_basis=h['exact_basis']))
                for target in d['missing_hit_ids']:
                    if d['trigger']=='death' and target==d['target_id']:
                        continue
                    output.append(dict(turn=turn,after_action=after,occurrence=occurrence,kind=kind,target_id=target,
                                       exact_nominal_basis=None))
    output.sort(key=lambda r:(r['occurrence'],r['target_id']))
    required_fixed = {(key,'mechty_fixed',target) for key,a in actions.items() if a['doll_id']==1051 and
                      a['resolved_skill_id'] in (10510502,10510512) and roster[1051]['rank']>=4 and
                      a['nominal_state']['mechty_dream_remaining'] for target in slots[key]}
    missing_fixed = sorted((key[0],key[1],target) for key,kind,target in required_fixed-fixed_seen)
    missing_grenades = sorted((key[0],key[1],stacks-index) for key,(index,stacks,_) in grenade_casts.items() if index!=stacks)
    missing_counters = sorted(counter_sources-used_counter_sources) if counter is not None else []
    complete = (replay['status']=='legal_under_supplied_rules' and not missing_fixed and not missing_grenades
                and not missing_counters and all(r['exact_nominal_basis'] is not None for r in output))
    totals = defaultdict(Fraction)
    for r in output:
        if r['exact_nominal_basis'] is not None:
            totals[r['turn']] += Fraction(r['exact_nominal_basis'])
    return dict(variant_id=vid, signature=signatures, rows=output, ledger=ledger, complete=complete,
                missing_fixed_targets=missing_fixed, missing_grenade_casts=missing_grenades, missing_tusk_counter_sources=missing_counters,
                final_tusk_counter=counter, tusk_counter_transitions=counter_transitions,
                automatic_tusk_counter_under_declared_rules=auto_counter, exact_known_basis_totals={str(t):str(v) for t,v in sorted(totals.items())})


def attach_special_totals(report, direct_round_totals):
    """Provide a separate, explicitly mixed research total; never rank on it."""
    report['combined_nominal_round_totals'] = []
    if not report['all_bases_available'] or not direct_round_totals:
        return
    special = {v['variant_id']:v['exact_known_basis_totals'] for v in report['variants']}
    for row in direct_round_totals:
        basis = Fraction(special[row['variant_id']].get(str(row['turn']),'0'))
        report['combined_nominal_round_totals'].append(dict(variant_id=row['variant_id'],turn=row['turn'],
            exact_special_basis=str(basis), exact_mixed_research_totals={m:str(Fraction(v)+basis) for m,v in row['exact_expected_totals'].items()}))
