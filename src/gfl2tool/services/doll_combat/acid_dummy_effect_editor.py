"""Opt-in fixed sequence extension. Explicit resources, support operands and nominal acid ledger.

No live trigger inference, automatic equipment activation or change to release scoring.
"""
import json
from copy import deepcopy

from ..combat_formula_research import _number
from .acid_account_experiments import _token
from .acid_dummy_editor import NUMBER_FIELDS, build_sequence_condition, choices
from .acid_dummy_repetitions import repetition_options
from .acid_dummy_workbench import MAX_INPUT_BYTES
from .acid_formula_comparison import LITERAL
from .acid_matrix_dynamic import OPERANDS
from .acid_matrix_target_modifiers import configure_nominal_defense, NOMINAL_DEFENSE_MODES
from .acid_schedule_nominal import AREA, ULT
from .acid_prospective_research import plan_acid_experiments
from .peritya_support import nominal_support_skill
from .receipts import _bool, _int, _shape
from .acid_dummy_scope_editor import apply_scope
from .acid_dummy_lifecycle_editor import lifecycle_template, build_lifecycle
from .acid_dummy_multi_editor import multi_template, apply_multi
from .acid_element_context import ACID_SKILLS
from .acid_matrix_toxic_cast import TOXIC_CASTS
from .acid_matrix_ultimate_area import configure_ultimate_area
from .acid_matrix_global_ultimate import configure_global_ultimate, GLOBAL_ULTS


def _members(report, rows):
    ids = {r['doll_id'] for r in rows}
    members = {m['doll_id']: m for m in report['members'] if m['status'] == 'current_loadout_candidate' and m['doll_id'] in ids}
    if set(members) != ids or any(not m.get('loadout') for m in members.values()):
        raise ValueError('연속 행동 인형의 현재 장비 확인 필요')
    return members


def effect_template(report, rows, turns, *, support, acid, lifecycle=False, target_count=1):
    """Detached, deliberately unconfirmed JSON form bound to the current sequence."""
    _int(target_count, 1, 3, '연구 대상 수')
    if target_count>1 and not lifecycle:
        raise ValueError('다중 적 연구에는 독성 수명 필요')
    if _bool(lifecycle) and not _bool(acid):
        raise ValueError('독성 수명에는 강산 원장 필요')
    if not (_bool(support) | _bool(acid)):
        raise ValueError('지원 또는 강산 원장 선택 필요')
    build_sequence_condition(report, rows, turns, 1, confirm_fixed_sequence=True)
    members = _members(report, rows)
    skills = {did: {r['skill_id'] for r in rows if r['doll_id'] == did} for did in members}
    if acid:
        if 1052 not in members or (not lifecycle and any(t != 1 for t in turns)):
            raise ValueError('강산 원장은 클루카이 포함 동일 턴 행동만 지원합니다.')
        keys = members[1052].get('loadout', {}).get('other_key_ids', [])
        if 205201 in keys or 205205 in keys:
            raise ValueError('현재 강산 원장은 해당 클루카이 고유키 변형을 지원하지 않습니다.')
        ult = [c['skill_id'] for c in choices(report) if c['doll_id'] == 1052 and c['skill_id'] in ULT]
        if len(ult) != 1:
            raise ValueError('현재 돌파 결전기 참조 필요')
        skills[1052].add(ult[0])
    units = [dict(doll_id=did, point_cap=None, initial_points=None, turn_gain=None, turn_cooldown_tick=None,
                  skills=[dict(skill_id=sid, initial_cooldown=None, cost=None, gain=None, cooldown=None)
                          for sid in sorted(sids)]) for did, sids in sorted(skills.items())]
    profile = None
    if support:
        if 1021 not in members or not members[1021].get('loadout'):
            raise ValueError('페리티아 현재 장비 및 주 행동 등록 필요')
        rank = members[1021]['rank']
        leap = 921021 in members[1021]['loadout'].get('other_key_ids', [])
        rules = []
        for cid, row in enumerate(rows, 1):
            if row['doll_id'] != 1021 and row['skill_id'] in AREA:
                rule = dict(source_case_id=cid, enabled=False, moved_before=None,
                            normal=[dict.fromkeys(OPERANDS) | {'effective_resistance_raw': ''}, dict.fromkeys(OPERANDS) | {'effective_resistance_raw': ''}])
                if leap:
                    rule['leap'] = [dict.fromkeys(OPERANDS) | {'effective_resistance_raw': ''}, dict.fromkeys(OPERANDS) | {'effective_resistance_raw': ''}]
                rules.append(rule)
        if not rules:
            raise ValueError('지원 가능한 검토된 아군 범위 행동 필요')
        profile = dict(rank=rank, leap=leap, initial_used=None, rules=rules)
    ledger = None
    if acid:
        ledger = dict(rank=members[1052]['rank'], initial_counter=None, initial_stacks=None,
                      support_key=205204 in keys)
        if lifecycle:
            ledger['lifecycle'] = lifecycle_template(turns)
            if target_count>1:
                ledger['multi_target'] = multi_template(turns,target_count)
        if ledger['rank'] >= 2:
            ledger['defense_research'] = None
    return dict(sequence_token=_token(dict(capture=report['capture_token'], rows=rows, turns=turns)),
                confirmed_effect_scope=False, confirmed_resources=False, confirmed_effective_operands=False,
                units=units, support=profile, acid=ledger)


def _operands(profiles, sid, cid):
    if type(profiles) is not list or len(profiles) != 2:
        raise ValueError('지원 피해는 미붕괴·붕괴 입력 2개 필요')
    result = []
    for broken, op in zip((False, True), profiles):
        _shape(op, OPERANDS)
        if any(v is None for k, v in op.items() if k != 'effective_resistance_raw'):
            raise ValueError('지원 피해 능력치 및 보정 입력 필요')
        for field in NUMBER_FIELDS:
            if type(op[field]) is not str or len(op[field]) > 128:
                raise ValueError('지원 피해 능력치는 정확한 숫자 문자열 필요')
        if _number(op['crit_rate_percent'], '치명률') > 100:
            raise ValueError('치명률 0~100 필요')
        # No resistance is explicitly represented by null, as in the existing engine.
        plan_acid_experiments(dict(compare_intermediate=False, cases=[dict(case_id=1,
            element='acid' if sid == 102109081 else 'physical', coefficient_permille=LITERAL[sid][1], **op)]))
        result.append(dict(case_id=cid, broken=broken, critical=None, operands=deepcopy(op)))
    return result


def _apply_fallback(profile, rows, cfg, policy):
    fallback = profile['fallback']
    _shape(fallback, ('assume_first_alive_legal','choices'))
    if not _bool(fallback['assume_first_alive_legal']):
        raise ValueError('대체 대상의 명시적 적법성 가정 필요')
    support = policy.get('peritya_support')
    choices = fallback['choices']
    count = len(profile['secondary'])+1
    if type(choices) is not list or not 1<=len(choices)<=len(rows)*(count-1):
        raise ValueError('대체 대상 목록 필요')
    seen = set()
    for i, choice in enumerate(choices, 1):
        if not isinstance(choice, dict) or not {'base_case_id','target_id','operands'} <= choice.keys():
            raise ValueError('대체 대상 입력 필요')
        cid = _int(choice['base_case_id'],1,len(rows),'원래 행동')
        tid = _int(choice['target_id'],1,count,'대체 대상')
        if tid==profile['action_target_ids'][cid-1] or (cid,tid) in seen:
            raise ValueError('원래 대상 또는 중복 대체 대상 불가')
        seen.add((cid,tid))
        sid = rows[cid-1]['skill_id']
        eligible = support is not None and rows[cid-1]['doll_id'] != 1021 and sid in AREA
        _shape(choice, ('base_case_id','target_id','operands') + (('support',) if eligible else ()))
        operands = choice['operands']
        if type(operands) is not list or len(operands)!=2:
            raise ValueError('대체 대상 미붕괴·붕괴 입력 필요')
        alt_id = 30+i
        for broken, op in zip((False,True),operands):
            _shape(op, OPERANDS)
            for field in NUMBER_FIELDS:
                if type(op[field]) is not str or len(op[field])>128:
                    raise ValueError('대체 대상 피해 능력치는 정확한 숫자 문자열 필요')
            if _number(op['crit_rate_percent'], '치명률') > 100:
                raise ValueError('치명률 0~100 필요')
            plan_acid_experiments(dict(compare_intermediate=False,cases=[dict(case_id=1,
                element='acid' if sid in ACID_SKILLS else 'physical',coefficient_permille=LITERAL[sid][1],**op)]))
            cfg['conditions'].append(dict(case_id=alt_id,broken=broken,critical=None,operands=deepcopy(op)))
        policy['choices'].append(dict(base_case_id=cid,case_id=alt_id,skill_id=sid,target_id=tid))
        if eligible:
            entry = choice['support']
            if not isinstance(entry,dict) or 'enabled' not in entry:
                raise ValueError('대체 대상별 지원 여부 명시 필요')
            enabled = _bool(entry['enabled'])
            leap = 'assume_leap_primary_only' in support
            _shape(entry, ('enabled','moved_before','normal') + (('leap',) if leap else ()) if enabled else ('enabled',))
            if enabled:
                rank = support['rank']
                rule = dict(source_case_id=alt_id,case_id=50+i,moved_before=_bool(entry['moved_before']))
                cfg['conditions'].extend(_operands(entry['normal'],nominal_support_skill(rank,False,1),50+i))
                if leap:
                    rule['leap_case_id'] = 70+i
                    cfg['conditions'].extend(_operands(entry['leap'],nominal_support_skill(rank,True,3),70+i))
                support['rules'].append(rule)
    policy['assume_first_alive_fallback'] = True


def extra_action_template():
    """Opt-in hypothetical grants; no actual skill trigger is inferred."""
    return dict(assume_order_independent_operands=False, assume_required_normal_cost=False,
                grants=[dict(source_case_id=None, trigger=None, recipient_doll_id=None,
                             skill_id=None, target_id=None,
                             operands=[dict.fromkeys(OPERANDS), dict.fromkeys(OPERANDS)],
                             support=None)])


def ultimate_recast_template(rows, *, target_count=None):
    """Unconfirmed static footprint and one explicit repeat of a primary ultimate."""
    primary = [(i, r) for i, r in enumerate(rows, 1) if r['skill_id'] in ULT]
    if not primary:
        raise ValueError('결전기 주 행동 필요')
    source, row = primary[0]
    profile = extra_action_template()
    profile['grants'][0].update(source_case_id=source, trigger='ultimate_recast',
        recipient_doll_id=1052, skill_id=row['skill_id'], recast_resource_mode=None)
    profile['ultimate_area'] = dict(casts=[dict(case_id=cid,dash_distance=None,secondary_targets=[])
        for cid in [i for i, _ in primary]+[21]], boss_ids=[], bonus_mode=None,
        assume_static_declared_area=False, assume_base_excludes_ultimate_bonuses=False,
        assume_action_start_operands=False, assume_fixed_secondary_base_damage=False,
        assume_floor_after_base_damage=False, assume_primary_only_support=False,
        assume_no_other_area_effects=False)
    if row['skill_id'] in GLOBAL_ULTS and target_count is not None:
        _int(target_count, 1, 3, '연구 대상 수')
        ids = range(1,target_count+1)
        profile['global_ultimate'] = dict(attack=None,
            tick_areas=[dict(target_id=i,tick_target_ids=[i],
                tick_damage_factors=[dict(target_id=i,factor_permille=None)]) for i in ids],
            forced_damage=[dict(origin=i,target_id=j,damage=None) for i in ids for j in ids],
            assume_after_action_grants=False,assume_snapshot_origins=False,
            assume_ticks_then_forced_id_order=False,assume_explicit_factors_floor=False,
            assume_no_enemy_action_or_duration_step=False,assume_no_other_global_effects=False)
    return profile


def _append_extra_choice(grant, cfg, support, did, sid, cid, normal_id, leap_id):
    """Compile one explicit direct/support candidate without copying other operands."""
    ops = grant['operands']
    if type(ops) is not list or len(ops)!=2:
        raise ValueError('추가 행동 미붕괴·붕괴 입력 필요')
    for broken, op in zip((False, True), ops):
        _shape(op, OPERANDS)
        for field in NUMBER_FIELDS:
            if type(op[field]) is not str or len(op[field])>128:
                raise ValueError('추가 행동 피해 능력치는 정확한 숫자 문자열 필요')
        if _number(op['crit_rate_percent'], '치명률') > 100:
            raise ValueError('치명률 0~100 필요')
        plan_acid_experiments(dict(compare_intermediate=False,cases=[dict(case_id=1,
            element='acid' if sid in ACID_SKILLS else 'physical',coefficient_permille=LITERAL[sid][1],**op)]))
        cfg['conditions'].append(dict(case_id=cid,broken=broken,critical=None,operands=deepcopy(op)))
    entry = grant['support']
    eligible = support is not None and did!=1021 and sid in AREA
    if not eligible:
        if entry is not None:
            raise ValueError('지원 불가능한 추가 행동은 support=null 필요')
        return
    if not isinstance(entry,dict) or 'enabled' not in entry:
        raise ValueError('추가 행동 지원 여부 명시 필요')
    enabled = _bool(entry['enabled'])
    leap = 'assume_leap_primary_only' in support
    _shape(entry, ('enabled','moved_before','normal') + (('leap',) if leap else ()) if enabled else ('enabled',))
    if enabled:
        rank = support['rank']
        rule = dict(source_case_id=cid,case_id=normal_id,moved_before=_bool(entry['moved_before']))
        cfg['conditions'].extend(_operands(entry['normal'],nominal_support_skill(rank,False,1),normal_id))
        if leap:
            rule['leap_case_id'] = leap_id
            cfg['conditions'].extend(_operands(entry['leap'],nominal_support_skill(rank,True,3),leap_id))
        support['rules'].append(rule)


def _apply_extra_actions(profile, rows, cfg, policy, target_count, primary_targets):
    _shape(profile, tuple(extra_action_template()) + tuple(k for k in ('ultimate_area','global_ultimate','assume_first_alive_fallback') if isinstance(profile,dict) and k in profile))
    if not all(_bool(profile[k]) for k in ('assume_order_independent_operands', 'assume_required_normal_cost')):
        raise ValueError('추가 행동 순서 독립 피해 및 일반 비용 가정 확인 필요')
    first_alive = 'assume_first_alive_fallback' in profile
    if first_alive and (profile['assume_first_alive_fallback'] is not True or target_count not in (2,3) or
                        'toxic_lifecycle' not in policy.get('klukai_resource',{}).get('strong_acid',{}) or
                        policy['klukai_resource']['strong_acid'].get('defense_research')):
        raise ValueError('추가 행동 대체는 2~3기 독성 수명 및 명시 가정 필요 (동적 방어 제외)')
    alt_count = 0
    grants = profile['grants']
    if type(grants) is not list or not 1 <= len(grants) <= 6 or len(rows)+len(grants)>12:
        raise ValueError('추가 행동 1~6개, 전체 최대 12개 필요')
    units = {u['doll_id']: {s['skill_id'] for s in u['skills']} for u in policy['units']}
    support = policy.get('peritya_support')
    seen = set()
    rules = []
    for i, grant in enumerate(grants, 1):
        recast = isinstance(grant,dict) and grant.get('trigger')=='ultimate_recast'
        _shape(grant, tuple(extra_action_template()['grants'][0]) + (('recast_resource_mode',) if recast else ()) + (('fallback',) if isinstance(grant,dict) and 'fallback' in grant else ()))
        source = _int(grant['source_case_id'], 1, len(rows), '추가 행동 출발')
        did = _int(grant['recipient_doll_id'], 1, 1000000, '추가 행동 인형')
        sid = _int(grant['skill_id'], 1, 10**10, '추가 행동 스킬')
        tid = _int(grant['target_id'], 1, target_count, '추가 행동 대상')
        trigger = grant['trigger']
        if source in seen or trigger not in ('cast_complete', 'direct_target_killed', 'ultimate_recast') or sid not in units.get(did, set()):
            raise ValueError('주 행동당 추가 행동 1개, 등록된 스킬 및 명시 발동 조건 필요')
        if recast and (did!=1052 or sid not in ULT or rows[source-1]['skill_id']!=sid or
                       grant['recast_resource_mode'] not in ('normal_cost','normal_cost_ignore_cooldown')):
            raise ValueError('동일 클루카이 결전기 및 재시전 자원 가정 필요')
        seen.add(source)
        cid = 20+i
        _append_extra_choice(grant,cfg,support,did,sid,cid,120+i,220+i)
        choices = [dict(case_id=cid,skill_id=sid,target_id=tid)]
        alternatives = grant.get('fallback', [])
        if 'fallback' in grant and (not first_alive or type(alternatives) is not list or not 1<=len(alternatives)<=target_count-1):
            raise ValueError('추가 행동 대체 대상 목록 및 명시 가정 필요')
        targets = {tid}
        for alt in alternatives:
            _shape(alt, ('target_id','operands','support'))
            target = _int(alt['target_id'],1,target_count,'추가 행동 대체 대상')
            if target in targets:
                raise ValueError('추가 행동 원래 또는 중복 대체 대상 불가')
            targets.add(target)
            alt_count += 1
            alt_id = 90+alt_count
            _append_extra_choice(alt,cfg,support,did,sid,alt_id,140+alt_count,240+alt_count)
            choices.append(dict(case_id=alt_id,skill_id=sid,target_id=target))
        rules.append(dict(source_base_case_id=source,source_skill_id=rows[source-1]['skill_id'],
                          trigger=trigger,recipient_doll_id=did,choices=choices))
        if recast:
            rules[-1]['recast_resource_mode'] = grant['recast_resource_mode']
    if first_alive:
        if not alt_count or any(r['trigger']=='ultimate_recast' for r in rules):
            raise ValueError('추가 행동 대체 후보 필요 및 결전기 재시전 제외')
        policy.update(assume_first_alive_fallback=True,assume_extra_first_alive_fallback=True)
    recasts = any(r['trigger']=='ultimate_recast' for r in rules)
    if 'global_ultimate' in profile and not recasts:
        raise ValueError('6돌 필드 발동에는 결전기 재시전 연구 필요')
    if recasts != ('ultimate_area' in profile):
        raise ValueError('결전기 재시전 및 명시 범위 설정 필요')
    if recasts:
        klukai = policy.get('klukai_resource', {})
        acid = klukai.get('strong_acid', {})
        if ('toxic_lifecycle' not in acid or acid.get('defense_research') or
                any(sid in TOXIC_CASTS for sid in [r['skill_id'] for r in rows]+[g['skill_id'] for g in grants])):
            raise ValueError('재시전은 독성 수명 및 독립 강산 방어/독성 시전 제외 필요')
        if ('global_ultimate' in profile) != (klukai['rank']==6):
            raise ValueError('6돌 재시전에는 명시적 필드 발동 설정 필요 (다른 돌파에는 불가)')
        area = profile['ultimate_area']
        _shape(area, ultimate_recast_template(rows)['ultimate_area'])
        # Validate before scope enumeration, then again against the compiled state.
        cases = [(i, r['skill_id'], primary_targets[i-1]) for i,r in enumerate(rows,1)]
        cases.extend((20+i, g['skill_id'], g['target_id']) for i,g in enumerate(grants,1))
        options = {cid:[(dict(skill_id=sid),[dict(case_id=cid,target_id=tid)])] for cid,sid,tid in cases}
        configure_ultimate_area(area, range(1,target_count+1), klukai['rank'], options)
        klukai['ultimate_area'] = deepcopy(area)
        if klukai['rank']>=3:
            # Isolated ultimate pregrant; rank-six field activation is separately confirmed.
            klukai['toxic_cast'] = dict(forced_damage=[],normal_grant_timing='before_hit',count_forced_for_tusk=False,
                assume_declared_single_hit_only=True,assume_only_tracked_acid_debuffs=True,
                assume_direct_operands_action_start=True,assume_forced_after_deaths_and_tusk=True,
                assume_no_rank6_global_activation=True,assume_no_other_cast_effects=True)
        if klukai['rank']==6:
            global_cfg = profile['global_ultimate']
            if not isinstance(global_cfg,dict) or 'forced_damage' not in global_cfg:
                raise ValueError('6돌 강제 폭발 피해 입력 필요')
            raw = global_cfg['forced_damage']
            if type(raw) is not list or len(raw)!=target_count**2:
                raise ValueError('6돌 강제 폭발 모든 방향 및 자기 대상 피해 필요')
            seen_pairs = set()
            for hit in raw:
                _shape(hit, ('origin','target_id','damage'))
                pair = tuple(_int(hit[k],1,target_count,'강제 폭발 대상') for k in ('origin','target_id'))
                if pair in seen_pairs:
                    raise ValueError('강제 폭발 대상 쌍 중복')
                seen_pairs.add(pair)
                _int(hit['damage'],0,10**12,'강제 폭발 피해')
            field = {k:deepcopy(v) for k,v in global_cfg.items() if k!='forced_damage'}
            configure_global_ultimate(field,range(1,target_count+1),6,{sid for _,sid,_ in cases})
            klukai['toxic_cast'].update(assume_no_rank6_global_activation=False,
                global_ultimate=field,forced_damage=deepcopy(raw))
    cfg['max_actions'] = len(rows)+len(grants)
    policy.update(action_order='within_turn', assume_order_independent_operands=True,
                  extra_actions=rules, assume_extra_actions_required_normal_cost=True)


def _apply_leap_area(profile, cfg, policy, primary_targets, count):
    """Bind explicit target-local operands after all normal support IDs exist."""
    _shape(profile, ('assume_declared_targets','rules'))
    support = policy['peritya_support']
    targets = dict(enumerate(primary_targets, 1))
    targets.update((r['case_id'],r['target_id']) for r in policy['choices'])
    for grant in policy.get('extra_actions', ()):
        targets.update((r['case_id'],r['target_id']) for r in grant['choices'])
    if profile['assume_declared_targets'] is not True or count not in (2,3) or 'assume_leap_primary_only' not in support:
        raise ValueError('도약 장착 및 2~3기 명시 범위 가정 필요')
    enabled = {r['source_case_id']:r for r in support['rules']}
    raw = profile['rules']
    if type(raw) is not list or len(raw)!=len(enabled) or not raw:
        raise ValueError('활성 지원 출발 행동별 범위 목록 필요')
    used = {r['case_id'] for r in cfg['conditions']}
    free = iter(i for i in range(1,257) if i not in used)
    seen = set()
    for row in raw:
        _shape(row, ('source_case_id','targets'))
        cid = _int(row['source_case_id'],1,256,'도약 범위 출발')
        if cid not in enabled or cid in seen or cid not in targets:
            raise ValueError('도약 범위 출발 중복 또는 미등록')
        seen.add(cid)
        hits = row['targets']
        if type(hits) is not list or len(hits)>count-1:
            raise ValueError('도약 추가 대상 0~2기 필요')
        seen_targets = {targets[cid]}
        area = []
        for hit in hits:
            _shape(hit, ('target_id','operands'))
            tid = _int(hit['target_id'],1,count,'도약 추가 대상')
            if tid in seen_targets:
                raise ValueError('도약 중심 또는 중복 추가 대상 불가')
            seen_targets.add(tid)
            hid = next(free,None)
            if hid is None:
                raise ValueError('도약 추가 타격 ID 상한 초과')
            cfg['conditions'].extend(_operands(hit['operands'],nominal_support_skill(support['rank'],True,3),hid))
            area.append(dict(case_id=hid,target_id=tid))
        enabled[cid]['leap_area_hits'] = area
    if not any(r['leap_area_hits'] for r in enabled.values()):
        raise ValueError('도약 범위 추가 대상 한 기 이상 필요')
    del support['assume_leap_primary_only']
    support['assume_leap_declared_area'] = True


def build_effect_sequence(report, rows, turns, effects, *, confirm_fixed_sequence=False):
    _shape(effects, ('sequence_token', 'confirmed_effect_scope', 'confirmed_resources', 'confirmed_effective_operands', 'units', 'support', 'acid') + (('extra_actions',) if isinstance(effects,dict) and 'extra_actions' in effects else ()))
    multi = effects['acid'].get('multi_target') if isinstance(effects['acid'],dict) else None
    if isinstance(effects['acid'],dict) and 'multi_target' in effects['acid'] and (not isinstance(multi,dict) or not isinstance(multi.get('secondary'),list) or not 1<=len(multi['secondary'])<=2):
        raise ValueError('다중 적 연구 설정 필요')
    expected = effect_template(report, rows, turns, support=effects['support'] is not None, acid=effects['acid'] is not None, lifecycle=isinstance(effects['acid'],dict) and 'lifecycle' in effects['acid'], target_count=1+len(multi['secondary']) if multi is not None else 1)
    if effects['sequence_token'] != expected['sequence_token']:
        raise ValueError('행동 또는 계정 변경: 효과 설정 다시 확인 필요')
    for key in ('confirmed_effect_scope', 'confirmed_resources', 'confirmed_effective_operands'):
        if not _bool(effects[key]):
            raise ValueError('효과 범위·자원·피해 입력 명시 확인 필요')
    units = effects['units']
    if type(units) is not list or len(units) != len(expected['units']):
        raise ValueError('전체 행동 인형 자원 규칙 필요')
    for unit, template in zip(units, expected['units']):
        _shape(unit, template)
        if type(unit['doll_id']) is not int or unit['doll_id'] != template['doll_id']:
            raise ValueError('자원 인형 불일치')
        cap = _int(unit['point_cap'], 0, 1000, '지수 상한')
        _int(unit['initial_points'], 0, cap, '초기 지수')
        for key in ('turn_gain', 'turn_cooldown_tick'):
            _int(unit[key], 0, 1000, key)
        if type(unit['skills']) is not list or len(unit['skills']) != len(template['skills']):
            raise ValueError('전체 스킬 자원 규칙 필요')
        for skill, spec in zip(unit['skills'], template['skills']):
            _shape(skill, spec)
            if type(skill['skill_id']) is not int or skill['skill_id'] != spec['skill_id']:
                raise ValueError('현재 돌파 스킬 자원 규칙 불일치')
            for key in ('gain', 'cooldown', 'initial_cooldown'):
                _int(skill[key], 0, 1000, key)
            if skill['cost'] != 'all':
                _int(skill['cost'], 0, cap, '시전 비용')
    e = build_sequence_condition(report, rows, turns, 1, confirm_fixed_sequence=confirm_fixed_sequence)
    cfg = e['scenario']['config']
    policy = dict(objective='effective_hp_loss_then_expected_kills', assume_fixed_primary_slots=True,
                  assume_no_other_resource_or_trigger_changes=True, units=deepcopy(units), choices=[])
    support = effects['support']
    if support is not None:
        spec = expected['support']
        _shape(support, tuple(spec) + (('declared_leap_area',) if isinstance(support,dict) and 'declared_leap_area' in support else ()))
        if type(support['rank']) is not int or support['rank'] != spec['rank'] or _bool(support['leap']) is not spec['leap']:
            raise ValueError('현재 페리티아 돌파/도약 불일치')
        rank, leap = support['rank'], support['leap']
        used = _int(support['initial_used'], 0, 10 if rank == 6 else 6, '초기 지원 횟수')
        rules = []
        if type(support['rules']) is not list or len(support['rules']) != len(spec['rules']):
            raise ValueError('지원 출발 행동 목록 불일치')
        for rule, default in zip(support['rules'], spec['rules']):
            _shape(rule, default)
            cid = _int(rule['source_case_id'], 1, len(rows), '지원 출발 행동')
            if cid != default['source_case_id']:
                raise ValueError('지원 출발 행동 불일치')
            if not _bool(rule['enabled']):
                continue
            entry = dict(source_case_id=cid, case_id=100+cid, moved_before=_bool(rule['moved_before']))
            cfg['conditions'].extend(_operands(rule['normal'], nominal_support_skill(rank, False, 1), 100+cid))
            if leap:
                entry['leap_case_id'] = 200+cid
                cfg['conditions'].extend(_operands(rule['leap'], nominal_support_skill(rank, True, 3), 200+cid))
            rules.append(entry)
        policy['peritya_support'] = dict(rank=rank, initial_used=used, rules=rules,
            assume_fixed_eligibility_and_movement=True, assume_support_before_death_chain=True,
            **{('assume_leap_primary_only' if leap else 'assume_no_leap'): True})
    acid = effects['acid']
    if acid is not None:
        spec = expected['acid']
        _shape(acid, tuple(k for k in spec if k != 'defense_research') + (('defense_research',) if 'defense_research' in acid else ()))
        if type(acid['rank']) is not int or acid['rank'] != spec['rank'] or _bool(acid['support_key']) is not spec['support_key']:
            raise ValueError('현재 클루카이 돌파/지원키 불일치')
        rank = acid['rank']
        stacks = _int(acid['initial_stacks'], 0, 10 if rank < 2 else 15, '초기 강산 중첩')
        policy['klukai_resource'] = dict(rank=rank, support_key=acid['support_key'],
            initial_counter=_int(acid['initial_counter'], 0, 2, '초기 누적 카운터'), assume_no_single_enemy_turn_key=True,
            strong_acid=dict(initial_stacks=[dict(target_id=1, stacks=stacks)] if stacks else [],
                assume_same_turn_no_enemy_actions=True, assume_hit_grants_before_thresholds=True,
                assume_no_other_stack_changes=True, assume_new_own_grant_one=True))
        if 'lifecycle' in acid:
            policy['klukai_resource']['strong_acid'] = build_lifecycle(acid['lifecycle'], turns, stacks)
            cfg.update(assume_no_death_effects=False, death_chain=dict(provider_alive=True,
                active_toxic_ids=[1] if acid['lifecycle']['initial_toxic_duration'] else [],
                distances=[], damage=[], spread_order='spread_before_damage',
                assume_action_end_bursts=True, assume_no_other_toxic_changes=True, assume_no_burst_stability_damage=True))
            e['scenario']['chain_rank'] = rank
            if multi is not None:
                apply_multi(e['scenario'],policy['klukai_resource']['strong_acid'],multi,turns,rank,cfg['death_chain'])
                if 'fallback' in multi:
                    _apply_fallback(multi,rows,cfg,policy)
        if acid.get('defense_research') is not None:
            research = acid['defense_research']
            _shape(research, ('assume_base_defense_excludes_strong_acid', 'assume_action_start_snapshot'))
            configure_nominal_defense(dict(research, defense_mode='none'), rank)
            policy['klukai_resource']['strong_acid']['defense_research'] = deepcopy(research)
        elif 'defense_research' in acid and rank < 2:
            raise ValueError('강산 방어 연구는 클루카이 2돌 이상 필요')
    if 'extra_actions' in effects:
        if multi is not None and 'fallback' in multi and not (isinstance(effects['extra_actions'],dict) and effects['extra_actions'].get('assume_first_alive_fallback') is True):
            raise ValueError('명시적 추가 행동 대체 가정 없이는 함께 사용 불가')
        _apply_extra_actions(effects['extra_actions'], rows, cfg, policy, 1+len(multi['secondary']) if multi else 1, multi['action_target_ids'] if multi else [1]*len(rows))
        e['protocol']['coverage_confirmed'] = False
    if support is not None and 'declared_leap_area' in support:
        if multi is None or acid.get('defense_research') is not None:
            raise ValueError('도약 범위는 다중 적 독성 수명 연구 필요 (동적 직접 방어 제외)')
        _apply_leap_area(support['declared_leap_area'],cfg,policy,multi['action_target_ids'],1+len(multi['secondary']))
        e['protocol']['coverage_confirmed'] = False
    cfg['skill_policy'] = policy
    e['protocol']['setup_label'] = 'account-effects-'+_token(dict(sequence=e['protocol']['setup_label'], effects=effects))
    e['label'] = 'fixed-effect-sequence-1'
    if support is not None and not policy['peritya_support']['rules']:
        raise ValueError('지원 출발 행동 한 개 이상 활성화 필요')
    return e


def effect_editor_bytes(report, rows, turns, effects, *, confirm_fixed_sequence=False,
                        assume_independent_runs=False, error_probability='1/20', max_runs=200,
                        damage_filter=None, assume_receipt_counter_matches=False):
    if not _bool(assume_independent_runs):
        raise ValueError('독립 동일분포 반복 가정 확인 필요')
    statistics = dict(error_probability=error_probability, max_runs=max_runs)
    repetition_options(statistics)
    e = build_effect_sequence(report, rows, turns, effects, confirm_fixed_sequence=confirm_fixed_sequence)
    e = apply_scope(e, rows, turns, effects, damage_filter=damage_filter,
                    assume_receipt_counter_matches=assume_receipt_counter_matches)
    variants = [dict(label='base', research_modes={})]
    if (effects.get('acid') or {}).get('defense_research') is not None:
        variants = [dict(label='defense-'+mode, research_modes=dict(nominal_defense=mode)) for mode in NOMINAL_DEFENSE_MODES]
    raw = json.dumps(dict(experiments=[e], variants=variants,
                          statistics=dict(statistics, assume_independent_runs=True)), ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('실측 입력 크기 제한 초과')
    return raw
