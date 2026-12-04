"""Offline editor for account-derived isolated direct-hit conditions."""
import json
import re

from ..combat_formula_research import _number
from .acid_dummy_account import _draft
from .acid_account_experiments import _token
from .acid_loadout_research import resolve_acid_loadout_terms
from ..combat_effect_rules import REVISION
from .acid_dummy_workbench import MAX_INPUT_BYTES
from .acid_prospective_research import plan_acid_experiments
from .acid_schedule_vitals import _nominal_stability
from .acid_stacking_research import SCALARS
from .acid_dummy_repetitions import repetition_options
from .dummy_validation import _text
from .receipts import _bool, _int, _shape
from .acid_dummy_scope_editor import apply_scope

DOLL_NAMES = {1021: '페리티아', 1051: '미슈티', 1052: '클루카이'}
NUMBER_FIELDS = ('final_attack', 'target_defense', 'base_bonus_percent', 'crit_rate_percent', 'crit_damage_percent')
INTEGER_FIELDS = ('weakness_count', 'cover_reduction_permille', 'effective_resistance_raw', 'hp', 'stability')
CONFIRMATIONS = ('coverage_confirmed', 'assume_no_external_changes', 'assume_no_death_effects',
                 'assume_independent_conditional_hits', 'operands_confirmed')


def choices(report):
    return [dict(doll_id=m['doll_id'], rank=m['rank'], **s) for m in report['members']
            if m['status'] == 'current_loadout_candidate' for s in m['skills']
            if _nominal_stability(s['skill_id']) is not None]


def _choice(report, did, sid):
    if type(did) is int and type(sid) is int:
        for c in choices(report):
            if (c['doll_id'], c['skill_id']) == (did, sid):
                return c
    raise ValueError('현재 계정 돌파의 검토된 스킬만 선택 가능')


def new_condition(report, did, sid, *, use_panel_candidates=False):
    _choice(report, did, sid)
    _bool(use_panel_candidates)
    result = dict(doll_id=did, skill_id=sid, stage='', game_build='', damage_scope='predicted_damage',
                  broken=None, terms='', no_resistance=False, **dict.fromkeys(NUMBER_FIELDS + INTEGER_FIELDS, ''),
                  **dict.fromkeys(CONFIRMATIONS, False))
    if use_panel_candidates:
        member = next(m for m in report['members'] if m['doll_id'] == did)
        for field, metric in member['panel_candidates'].items():
            if metric['status'] == 'calculated_not_game_verified' and metric['candidate'] is not None:
                result[field] = metric['candidate']
    return result


def _integer(value, lo, hi, label):
    if not isinstance(value, str) or not re.fullmatch(r'-?[0-9]{1,13}', value.strip()):
        raise ValueError(f'{label}: 정수 입력 필요')
    return _int(int(value), lo, hi, label)


def parse_terms(text):
    if not isinstance(text, str) or len(text) > 8192:
        raise ValueError('피해 보정 입력 크기 오류')
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        pair = line.split(':')
        if len(pair) != 2 or pair[0].strip() not in SCALARS:
            raise ValueError('피해 보정은 검토된 계열:원시 천분율 형식 필요')
        rows.append(dict(scalar=pair[0].strip(), raw_permille=_integer(pair[1], -1000, 1000000, '피해 보정')))
    if len(rows) > 64:
        raise ValueError('피해 보정 최대 64개')
    return rows


def loadout_template(report, row):
    """Detached, unconfirmed state of reviewed gear for the selected hit."""
    _choice(report, row['doll_id'], row['skill_id'])
    if report['revision'] != REVISION:
        raise ValueError('장비 참조 리비전 불일치')
    member = next(m for m in report['members'] if m['doll_id'] == row['doll_id'])
    template = member.get('template')
    if not template or not member.get('loadout'):
        raise ValueError('검증된 현재 장비 참조 필요')
    return dict(doll_id=row['doll_id'], skill_id=row['skill_id'], capture_token=report['capture_token'],
                state={k: None for k in template['state'] if k != 'target_stability_broken'},
                key_confirmations=dict.fromkeys(template['key_confirmations']),
                broken=row['broken'], weakness_count=_integer(row['weakness_count'], 0, 2, '약점 개수'),
                confirmed_loadout=False, confirmed_no_overlap=False)


def preview_loadout(report, row, profile):
    """Resolve only reviewed damage terms; all other effects remain manual operands."""
    choice = _choice(report, row['doll_id'], row['skill_id'])
    template = loadout_template(report, row)
    _shape(profile, template)
    for field in ('doll_id', 'skill_id', 'capture_token'):
        if type(profile[field]) is not type(template[field]) or profile[field] != template[field]:
            raise ValueError('장비 발동 확인과 계정·스킬 불일치')
    _shape(profile['state'], template['state'])
    _shape(profile['key_confirmations'], template['key_confirmations'])
    if not _bool(profile['confirmed_loadout']) or not _bool(profile['confirmed_no_overlap']):
        raise ValueError('현재 장비와 중복 배제 확인 필요')
    if _bool(profile['broken']) is not _bool(row['broken']) or _int(profile['weakness_count'], 0, 2, '약점 개수') != template['weakness_count']:
        raise ValueError('장비 발동 상태와 타격 상태 불일치: 다시 확인 필요')
    if any(v is None for v in (*profile['state'].values(), *profile['key_confirmations'].values())):
        raise ValueError('장비 및 키의 모든 발동 상태 입력 필요')
    if profile['state']['out_of_turn'] is not False:
        raise ValueError('고정 주 행동 편집기는 행동 외 타격을 지원하지 않습니다.')
    member = next(m for m in report['members'] if m['doll_id'] == row['doll_id'])
    context = {k: v for k, v in member['loadout'].items() if k != 'other_key_ids'}
    context.update(confirmed_no_overlap=True, state=dict(profile['state']), key_confirmations=profile['key_confirmations'])
    hit = dict(unit_id=row['doll_id'], acid_element_context=dict(observed_element_id=4 if choice['element'] == 'acid' else 0,
               observed_weakness_count=profile['weakness_count'], observed_broken_before=profile['broken']))
    result = resolve_acid_loadout_terms(context, hit, [])
    if result['unresolved']:
        raise ValueError('미해석 장비 효과: '+json.dumps(result['unresolved'], ensure_ascii=False))
    return result


def build_condition(report, row, index):
    if type(row) is not dict:
        raise ValueError('행동 조건 객체 필요')
    linked = 'loadout_profile' in row
    _shape(row, ('doll_id', 'skill_id', 'stage', 'game_build', 'damage_scope', 'broken', 'terms', 'no_resistance')
           + NUMBER_FIELDS + INTEGER_FIELDS + CONFIRMATIONS + (('loadout_profile',) if linked else ()))
    _int(index, 1, 6, '실험 번호')
    choice = _choice(report, row['doll_id'], row['skill_id'])
    for field in CONFIRMATIONS:
        if not _bool(row[field]):
            raise ValueError(f'실험 확인 필요: {field}')
    for field in ('stage', 'game_build'):
        _text(row[field])
    if row['damage_scope'] not in ('predicted_damage', 'effective_hp_loss'):
        raise ValueError('피해 집계 범위 선택 필요')
    broken = _bool(row['broken'])
    if _bool(row['no_resistance']):
        if row['effective_resistance_raw'] != '':
            raise ValueError('저항 없음과 저항 수치 동시 입력 불가')
        resistance = None
    else:
        resistance = _integer(row['effective_resistance_raw'], -1000000000, 1000, '유효 저항')
    operands = {}
    for field in NUMBER_FIELDS:
        value = row[field]
        if not isinstance(value, str) or len(value) > 128:
            raise ValueError(f'{field}: 숫자 문자열 필요')
        operands[field] = str(_number(value.strip(), field))
    if _number(operands['crit_rate_percent'], '치명률') > 100:
        raise ValueError('치명률 0~100 필요')
    operands.update(weakness_count=_integer(row['weakness_count'], 0, 2, '약점 개수'),
                    cover_reduction_permille=_integer(row['cover_reduction_permille'], 0, 1000, '엄폐 감소'),
                    effective_resistance_raw=resistance, terms=parse_terms(row['terms']))
    if linked:
        if operands['terms']:
            raise ValueError('장비 연동과 수동 피해 보정 동시 사용 불가')
        resolved = preview_loadout(report, row, row['loadout_profile'])
        operands['terms'] = [{k: t[k] for k in ('scalar', 'raw_permille')} for t in resolved['terms']]
    plan_acid_experiments(dict(compare_intermediate=False, cases=[dict(case_id=1, element=choice['element'],
        coefficient_permille=choice['coefficient_permille'], **operands)]))
    hp = _integer(row['hp'], 1, 10**12, '적 체력')
    stability = _integer(row['stability'], 0, 1000000, '적 안정 지수')
    e = _draft(choice, choice, report['capture_token'])
    e['label'] += f'-{index}'
    e['protocol']['setup_label'] += f'-{index}'
    if linked:
        e['protocol']['setup_label'] = 'account-loadout-'+_token(dict(capture=report['capture_token'], row=row, index=index))
    e['protocol'].update(stage=row['stage'], game_build=row['game_build'], damage_scope=row['damage_scope'], coverage_confirmed=True)
    scenario = e['scenario']
    scenario['states']['1'].update(hp=hp, stability=stability, broken=broken)
    cfg = scenario['config']
    cfg.update(assume_no_external_changes=True, assume_no_death_effects=True)
    cfg['critical_branching']['assume_independent_conditional_hits'] = True
    cfg['conditions'][0].update(broken=broken, operands=operands)
    return e


def build_editor_input(report, rows, *, assume_independent_runs=False, error_probability='1/20', max_runs=200):
    if type(rows) is not list or not 1 <= len(rows) <= 6:
        raise ValueError('실험 조건 1~6개 필요')
    if not _bool(assume_independent_runs):
        raise ValueError('독립 동일분포 반복 가정 확인 필요')
    statistics = dict(error_probability=error_probability, max_runs=max_runs)
    repetition_options(statistics)
    return dict(experiments=[build_condition(report, row, i) for i, row in enumerate(rows, 1)],
                variants=[dict(label='base', research_modes={})], statistics=dict(statistics, assume_independent_runs=True))


def editor_bytes(report, rows, **kwargs):
    raw = json.dumps(build_editor_input(report, rows, **kwargs), ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('실측 입력 크기 제한 초과')
    return raw


def alternate_condition(report, row, alternate):
    """Validate a full independently confirmed operand profile for the opposite break state."""
    base = build_condition(report, row, 1)
    other = build_condition(report, alternate, 1)
    for key in ('doll_id', 'skill_id', 'stage', 'game_build', 'damage_scope', 'hp', 'stability'):
        if row[key] != alternate[key]:
            raise ValueError('대체 보정의 인형·스킬·초기 적 상태 및 실측 조건은 같아야 합니다.')
    if alternate['broken'] is row['broken']:
        raise ValueError('대체 보정은 반대 안정 붕괴 상태여야 합니다.')
    return {base['scenario']['config']['conditions'][0]['broken']: base['scenario']['config']['conditions'][0]['operands'],
            other['scenario']['config']['conditions'][0]['broken']: other['scenario']['config']['conditions'][0]['operands']}


def build_sequence_condition(report, rows, turns, index, *, confirm_fixed_sequence=False):
    """Compose declared direct hits only, with one shared target and no new effects.

    Each row's HP/stability/broken is the *initial* experiment state, not a
    reset at its action. Operands may be independently confirmed for each break state. Without
    an alternate profile the same operands must be valid in both states. The engine still
    propagates HP and stability and branches on each hit independently.
    """
    if type(rows) is not list or not 2 <= len(rows) <= 6:
        raise ValueError('연속 행동 2~6개 필요')
    if type(turns) is not list or len(turns) != len(rows):
        raise ValueError('행동별 턴 지정 필요')
    _int(index, 1, 6, '실험 번호')
    if not _bool(confirm_fixed_sequence):
        raise ValueError('고정 순서 및 양쪽 붕괴 상태의 보정값 확인 필요')
    for turn in turns:
        _int(turn, 1, 6, '행동 턴')
    if turns != sorted(turns) or set(turns) != set(range(1, turns[-1]+1)):
        raise ValueError('1턴부터 빈 턴 없이 순서대로 지정 필요')
    # Reuse all existing rank/ownership/operand/confirmation validation.
    entries, profiles = [], []
    for i, row in enumerate(rows, 1):
        if type(row) is not dict:
            raise ValueError('행동 조건 객체 필요')
        base = {k: v for k, v in row.items() if k != 'alternate'}
        entry = build_condition(report, base, i)
        entries.append(entry)
        if 'alternate' in row:
            if ('loadout_profile' in base) != ('loadout_profile' in row['alternate'] if isinstance(row['alternate'], dict) else False):
                raise ValueError('연속 행동의 양쪽 상태에 장비 발동 확인 필요')
            profiles.append(alternate_condition(report, base, row['alternate']))
        else:
            if 'loadout_profile' in base:
                raise ValueError('장비 연동 연속 행동은 반대 붕괴 상태도 확인 필요')
            op = entry['scenario']['config']['conditions'][0]['operands']
            profiles.append({False: op, True: op})
    first = entries[0]
    initial = first['scenario']['states']['1']
    protocol = first['protocol']
    if any(e['scenario']['states']['1'] != initial or
           any(e['protocol'][k] != protocol[k] for k in ('stage', 'game_build', 'damage_scope'))
           for e in entries[1:]):
        raise ValueError('연속 행동의 초기 적 상태 및 실측 조건은 모두 같아야 합니다.')
    slots = [(turn, row['doll_id']) for turn, row in zip(turns, rows)]
    if len(set(slots)) != len(slots):
        raise ValueError('같은 인형의 동일 턴 주 행동 중복 불가')
    scenario = first['scenario']
    config = scenario['config']
    conditions, actions, hits = [], [], []
    for cid, (turn, entry) in enumerate(zip(turns, entries), 1):
        source = entry['scenario']
        action = dict(source['future_actions']['1'][0], turn=turn, action_index=cid+1)
        hit = dict(source['timelines']['1'][0], turn=turn, action_index=cid+1, case_id=cid)
        for broken in (False, True):
            operands = profiles[cid-1][broken]
            # Rebuild nested terms as well; no shared mutable operands.
            op = dict(operands, terms=[dict(t) for t in operands['terms']])
            conditions.append(dict(case_id=cid, broken=broken, critical=None, operands=op))
        actions.append(action)
        hits.append(hit)
    config.update(max_actions=len(actions), conditions=conditions)
    scenario.update(future_actions={'1': actions}, timelines={'1': hits})
    protocol.update(turns=turns[-1], setup_label=f"account-{report['capture_token']}-sequence-{index}")
    if any('loadout_profile' in row for row in rows):
        protocol['setup_label'] = 'account-loadout-'+_token(dict(capture=report['capture_token'], rows=rows, turns=turns, index=index))
    first['label'] = f'fixed-sequence-{index}'
    return first


def sequence_editor_bytes(report, rows, turns, *, confirm_fixed_sequence=False,
                          assume_independent_runs=False, error_probability='1/20', max_runs=200,
                          damage_filter=None, assume_receipt_counter_matches=False):
    if not _bool(assume_independent_runs):
        raise ValueError('독립 동일분포 반복 가정 확인 필요')
    statistics = dict(error_probability=error_probability, max_runs=max_runs)
    repetition_options(statistics)
    experiment = build_sequence_condition(report, rows, turns, 1, confirm_fixed_sequence=confirm_fixed_sequence)
    experiment = apply_scope(experiment, rows, turns, damage_filter=damage_filter,
                             assume_receipt_counter_matches=assume_receipt_counter_matches)
    raw = json.dumps(dict(experiments=[experiment], variants=[dict(label='base', research_modes={})],
                          statistics=dict(statistics, assume_independent_runs=True)), ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('실측 입력 크기 제한 초과')
    return raw
