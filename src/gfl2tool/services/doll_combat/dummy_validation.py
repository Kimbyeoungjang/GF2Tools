"""Offline repeated dummy observations; no game control, fitting or score changes."""
from decimal import Decimal, localcontext
from fractions import Fraction
from copy import deepcopy
import hashlib
import json

from ..._version import __version__
from .damage_ledger import replay_damage_ledger
from .receipts import _int, _shape
from .team_round_search import search_team_rounds

PROTOCOL_FIELDS = ('stage', 'game_build', 'setup_label', 'turns', 'mode', 'damage_scope', 'coverage_confirmed')
SCENARIO_FIELDS = ('revision', 'members', 'model', 'tololo_initial', 'events')
MAX_RUNS = 200


def _text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 100 or not value.strip() or any(ord(c) < 32 for c in value):
        raise ValueError('1~100자 로컬 검증 조건 이름 필요')
    return value


def _protocol(protocol):
    _shape(protocol, PROTOCOL_FIELDS)
    for key in ('stage', 'game_build', 'setup_label'):
        _text(protocol[key])
    _int(protocol['turns'], 1, 64, '고정 검증 턴 수')
    if protocol['mode'] not in ('auto', 'manual_replay') or protocol['damage_scope'] not in ('engine_hits', 'all_recorded'):
        raise ValueError('전투 및 피해 집계 방식 필요')
    if type(protocol['coverage_confirmed']) is not bool:
        raise ValueError('피해 집계 범위 확인 여부 필요')


def _token(protocol, scenario):
    # Binds the exact input representation and source version, not identity or authentication.
    encoded = json.dumps(dict(protocol=protocol, scenario=scenario, version=__version__),
                         sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str, allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _expected(ledger, scope):
    if scope == 'engine_hits':
        return ledger['categories']['engine_hit']['expected_subtotal']
    return ledger['all_recorded_expected']


def prepare_dummy_plan(*, protocol, scenario):
    _protocol(protocol)
    _shape(scenario, SCENARIO_FIELDS)
    ledger = replay_damage_ledger(**scenario)
    if ledger['turns'] != list(range(1, protocol['turns']+1)):
        raise ValueError('1턴부터 고정 종료 턴까지의 재생 필요')
    has_scope_hits = any(r['kind']=='engine_hit' or protocol['damage_scope']=='all_recorded' for r in ledger['hits'])
    expected = _expected(ledger['total'], protocol['damage_scope']) if has_scope_hits else None
    # A full total is unknown when even one recorded component lacks context.
    flags = list(ledger['coverage_flags'])
    if not has_scope_hits:
        flags.append('no_recorded_attack')
    if not protocol['coverage_confirmed']:
        flags.append('unconfirmed_damage_scope')
    if protocol['damage_scope'] == 'engine_hits':
        # Missing auxiliary damage outside the explicitly isolated scope does not
        # invalidate the numerical engine subtotal, but still appears in ledger.
        flags = [f for f in flags if f != 'missing_observed_damage']
    return dict(plan_token=_token(protocol, scenario), model_version=__version__, protocol=dict(protocol),
                predicted_expected=expected, coverage_flags=flags,
                critical_only_hypothesis=ledger['critical_only_hypothesis'][protocol['damage_scope']],
                ledger=ledger, scope='Fixed explicit replay reference; not the expected policy of automatic combat. Averages cannot identify a missing mechanic by themselves.')


def _damage(value):
    # Game counter observations are nonnegative whole damage, never inferred.
    return _int(value, 0, 10**12, '실측 누적 피해')


def _statistics(samples, expected):
    n = len(samples)
    with localcontext() as ctx:
        ctx.prec = 60
        exact_mean = Fraction(sum(samples),n)
        avg = Decimal(exact_mean.numerator)/exact_mean.denominator
        exact_variance = sum(((Fraction(v)-exact_mean)**2 for v in samples),Fraction(0))/(n-1) if n>1 else None
        variance = Decimal(exact_variance.numerator)/exact_variance.denominator if exact_variance is not None else None
        sd = variance.sqrt() if variance is not None else None
        error = avg-expected if expected is not None else None
        return dict(count=n, mean=avg, minimum=min(samples), maximum=max(samples),
                    sample_variance=variance, sample_sd=sd, standard_error=sd/Decimal(n).sqrt() if sd is not None else None,
                    predicted_expected=expected, observed_minus_predicted=error,
                    relative_error_percent=error/expected*100 if expected not in (None, 0) else None,
                    prediction_inside_observed_range=min(samples)<=expected<=max(samples) if expected is not None else None)


def compare_dummy_runs(*, protocol, scenario, plan_token, runs):
    plan = prepare_dummy_plan(protocol=protocol, scenario=scenario)
    if plan_token != plan['plan_token']:
        raise ValueError('검증 계획 토큰 불일치: 전투 조건 또는 소스 버전 변경')
    if not isinstance(runs, list) or not 1 <= len(runs) <= MAX_RUNS:
        raise ValueError('실측 1~200회 필요')
    scope = protocol['damage_scope']
    units = {m['unit_id'] for m in plan['ledger']['members']}
    turns = set(plan['ledger']['turns'])
    targets = set(plan['ledger']['by_target'])
    ids, samples, by_unit, by_turn, by_target, excluded = set(), [], [], [], [], []
    matches = []
    for run in runs:
        required = {'run_id', 'same_setup', 'completed', 'turns', 'damage', 'path_matches'}
        if not isinstance(run, dict) or not required <= set(run) <= required | {'unit_damage', 'turn_damage', 'turn_cumulative', 'target_damage'}:
            raise ValueError('실측 기록 입력 오류')
        rid = _int(run['run_id'], 1, 1000000, '반복 실험 번호')
        if rid in ids:
            raise ValueError('중복 반복 실험 번호')
        ids.add(rid)
        for key in ('same_setup', 'completed'):
            if type(run[key]) is not bool:
                raise ValueError('동일 조건 및 완료 확인 필요')
        if run['path_matches'] is not None and type(run['path_matches']) is not bool:
            raise ValueError('행동 경로 일치 여부는 true/false/null 필요')
        _int(run['turns'], 0, 64, '실측 종료 턴')
        if not run['same_setup'] or not run['completed'] or run['turns'] != protocol['turns']:
            # Record exclusions explicitly. Do not selectively omit successful runs.
            if run['damage'] is not None:
                _damage(run['damage'])
            if any(k in run for k in ('unit_damage','turn_damage','turn_cumulative','target_damage')):
                raise ValueError('제외 기록에 상세 피해 집계 미지원')
            excluded.append(dict(run_id=rid, same_setup=run['same_setup'], completed=run['completed'], turns=run['turns'], damage=run['damage']))
            continue
        damage = _damage(run['damage'])
        samples.append(damage)
        matches.append(run['path_matches'])
        if 'turn_damage' in run and 'turn_cumulative' in run:
            raise ValueError('턴별 증가량과 누적량 중 하나만 입력 필요')
        for key, allowed, bucket in (('unit_damage', units, by_unit), ('turn_damage', turns, by_turn), ('turn_cumulative', turns, by_turn), ('target_damage', targets, by_target)):
            if key not in run:
                continue
            # Explicit list of local IDs rather than JSON object keys; all or none.
            records = run[key]
            if not isinstance(records, list) or len(records) != len(allowed):
                raise ValueError('상세 집계는 모든 인형·턴·대상 중 해당 종류 전체 필요')
            values = {}
            for record in records:
                _shape(record, ('id', 'damage'))
                ident = _int(record['id'], 1, 1000000, '상세 집계 ID')
                if ident not in allowed or ident in values:
                    raise ValueError('상세 집계 ID 불일치 또는 중복')
                values[ident] = _damage(record['damage'])
            if key == 'turn_cumulative':
                previous = 0
                for t in sorted(values):
                    current = values[t]
                    if current < previous:
                        raise ValueError('턴별 누적 피해는 감소할 수 없음')
                    values[t] = current-previous
                    previous = current
            if sum(values.values()) != damage:
                raise ValueError('상세 집계와 제대 총 피해 불일치')
            bucket.append(values)
    if not samples:
        raise ValueError('동일 조건 완료 실측 최소 1회 필요')
    flags = list(plan['coverage_flags'])
    if protocol['mode'] == 'auto':
        flags.append('automatic_policy_not_modeled')
    if not all(v is True for v in matches):
        flags.append('path_unconfirmed_or_different')
    if excluded:
        flags.append('excluded_attempts_present')
    if len(samples)<2:
        flags.append('single_sample')

    def details(bucket, groups):
        # Never mix different sample populations in the displayed decomposition.
        if len(bucket) != len(samples):
            return dict(status='incomplete' if bucket else 'not_supplied', sample_count=len(bucket), rows=None)
        return dict(status='complete', sample_count=len(bucket), rows={i:_statistics([r[i] for r in bucket], _expected(g, scope) if 'no_recorded_attack' not in plan['coverage_flags'] else None) for i,g in groups.items()})

    # Exact outcome membership is meaningful only for the supplied complete
    # damage scope and individually matched paths. It does not prove a model.
    diagnostics = dict(status='unavailable', checked_count=0, impossible_run_ids=None)
    if not plan['coverage_flags']:
        matched_runs = [(r['run_id'], r['damage']) for r in runs if r['same_setup'] and r['completed']
                        and r['turns']==protocol['turns'] and r['path_matches'] is True]
        if matched_runs:
            from .critical_distribution import critical_outcome_distribution
            distribution = critical_outcome_distribution([r for r in plan['ledger']['hits']
                            if scope=='all_recorded' or r['kind']=='engine_hit'])
            diagnostics['status'] = distribution['status']
            if distribution['outcomes'] is not None:
                masses = {r['damage']:r for r in distribution['outcomes']}
                diagnostics.update(checked_count=len(matched_runs), state_count=len(masses),
                    impossible_run_ids=[rid for rid,value in matched_runs if value not in masses],
                    scope='Exact outcome support under the fixed-replay critical-only hypothesis; not an actual game probability test.')
    return dict(plan_token=plan_token, model_version=__version__, protocol=dict(protocol),
                critical_outcome_diagnostics=diagnostics,
                status='descriptive_only' if flags else 'matched_replay_comparison', coverage_flags=flags,
                statistics=_statistics(samples, plan['predicted_expected']),
                critical_only_hypothesis=plan['critical_only_hypothesis'], excluded_attempts=excluded,
                attempt_count=len(runs), path_matched_count=sum(v is True for v in matches),
                by_unit=details(by_unit, plan['ledger']['by_unit']), by_turn=details(by_turn, plan['ledger']['by_turn']),
                by_target=details(by_target, plan['ledger']['by_target']),
                calibrated=False, optimizer_changed=False,
                scope='Descriptive repeated-run comparison. No fitted coefficients, independence assumption, confidence test, or accuracy certification. Relative error uses predicted damage as denominator; zero prediction has no percentage.')


def inspect_dummy_path_range(*, scenario):
    """Range of modeled complete paths, never a probability-weighted auto mean."""
    _shape(scenario, SCENARIO_FIELDS+('rounds',)+ (('action_library',) if 'action_library' in scenario else ()))
    out = search_team_rounds(**scenario)
    # Use only actual ranked leaves, not intermediate prefixes or dead ends.
    def key(path):
        return tuple((p['turn'], p['unit_id'], p['action_id']) for p in path)
    ranked = {key(p) for p in out['ordered_paths']}
    leaves = [r for r in out['branches'] if key(r['path']) in ranked]
    vals = [r['modeled_delta']['after'] for r in leaves]
    complete = bool(vals) and not out['boundary_failure_count'] and not any(
        k not in ('replayed', 'blocked') for k in out['status_counts'])
    return dict(status='complete_supplied_paths' if complete else 'incomplete',
                ranked_paths=len(vals), declared_paths=out['declared_orders'], status_counts=out['status_counts'],
                minimum_modeled=min(vals) if vals else None, maximum_modeled=max(vals) if vals else None,
                auto_expected=None, round_count=out['round_count'],
                paths=[dict(path=r['path'], expected_damage=r['modeled_delta']['after']) for r in leaves],
                scope='Engine-hit expected damage deltas over supplied complete paths only. Bounds are not actual damage bounds, include no policy probabilities, and do not include nominal or auxiliary damage.')


def select_dummy_path(*, scenario, path, protocol):
    """Materialize an explicitly selected completed path, never assume the best."""
    _shape(scenario, SCENARIO_FIELDS+('rounds',)+ (('action_library',) if 'action_library' in scenario else ()))
    _protocol(protocol)
    if not isinstance(path, list) or not path:
        raise ValueError('검증할 실제 행동 경로 선택 필요')
    search = search_team_rounds(**scenario, selected_path=path, selected_path_only=True)
    chosen = search['selected_path']
    if chosen['status'] != 'replayed':
        raise ValueError('선택 경로를 완료된 모델로 재생할 수 없음')
    fixed = {k:deepcopy(scenario[k]) for k in SCENARIO_FIELDS if k!='events'}
    fixed['events'] = chosen['replay_events']
    # Round search ranks deltas after its prefix; dummy validation uses the full
    # replay, so expose both instead of silently treating them as equal.
    plan = prepare_dummy_plan(protocol=protocol,scenario=fixed)
    return dict(protocol=deepcopy(protocol), scenario=fixed, path=deepcopy(path),
                path_engine_delta=chosen['modeled_delta']['after'], plan=plan)


def prepare_account_dummy_path(bundle, *, account, path, protocol, panel_session=None):
    from .team_account import prepare_account_round_input
    if not isinstance(account, dict) or 'panel_session' in account:
        raise ValueError('명시 계정 검증 시나리오 필요')
    arguments = deepcopy(account)
    if panel_session is not None:
        arguments['panel_session'] = panel_session
    prepared = prepare_account_round_input(bundle, **arguments)
    selected = select_dummy_path(scenario=prepared['scenario'],path=path,protocol=protocol)
    return dict(selected, loadout_coverage=prepared['loadout_coverage'], panel_coverage=prepared['panel_coverage'],
                account_scope=prepared['scope'])


def _path_key(path):
    if not isinstance(path,list) or not 1 <= len(path) <= 24:
        raise ValueError('관측 행동 경로 1~24개 필요')
    for item in path:
        _shape(item, ('turn','unit_id','action_id'))
        _int(item['turn'],1,64,'행동 턴')
        _int(item['unit_id'],1,1000000,'행동 인형')
        _text(item['action_id'])
    return tuple((p['turn'],p['unit_id'],p['action_id']) for p in path)


def prepare_dummy_cohort(*, protocol, scenario):
    """Bind a common supplied round plan, not an assumed automatic policy."""
    _protocol(protocol)
    if protocol['mode'] != 'auto':
        raise ValueError('자동전투 경로별 비교 프로토콜 필요')
    path_range = inspect_dummy_path_range(scenario=scenario)
    if (not path_range['paths'] or path_range['round_count'] != protocol['turns']
            or path_range['paths'][0]['path'][0]['turn'] != 1):
        raise ValueError('고정 턴 수의 모델 경로 필요')
    return dict(cohort_token=_token(protocol,scenario), protocol=dict(protocol), path_range=path_range,
                scope='Observed-path cohort only. The candidate range is not a probability distribution.')


def compare_dummy_cohort(*, protocol, scenario, cohort_token, runs):
    """Stratify auto observations by actual recorded path, not best path.

    Unknown/unmodeled paths remain in the overall observed mean. Only when
    every eligible attempt has a modeled path and comparable scope can the
    path-frequency-weighted *conditional reference* be calculated.
    """
    cohort = prepare_dummy_cohort(protocol=protocol,scenario=scenario)
    if cohort_token != cohort['cohort_token']:
        raise ValueError('경로 집단 검증 토큰 불일치')
    if not isinstance(runs,list) or not 1<=len(runs)<=MAX_RUNS:
        raise ValueError('실측 1~200회 필요')
    available = {_path_key(r['path']):r['path'] for r in cohort['path_range']['paths']}
    grouped, normalized, keys_by_id = {}, [], {}
    for r in runs:
        if not isinstance(r,dict) or 'path' not in r or 'path_matches' in r:
            raise ValueError('관측 경로 또는 null 명시 필요')
        if 'target_damage' in r:
            raise ValueError('대상별 피해 상세는 고정 단일 경로 검증에서만 지원')
        key = _path_key(r['path']) if r['path'] is not None else None
        row = {k:deepcopy(v) for k,v in r.items() if k!='path'}
        row['path_matches'] = True if key in available else None
        normalized.append(row)
        rid = _int(row.get('run_id'),1,1000000,'반복 실험 번호')
        keys_by_id[rid] = key
    # Validate the common observation schema against a real supplied replay.
    # Its prediction is never used as the pooled prediction.
    first = next(iter(available))
    cache = {first:select_dummy_path(scenario=scenario,path=available[first],protocol=protocol)}
    ref = cache[first]
    pooled = compare_dummy_runs(protocol=protocol,scenario=ref['scenario'],
                                plan_token=ref['plan']['plan_token'],runs=normalized)
    excluded_ids = {r['run_id'] for r in pooled['excluded_attempts']}
    eligible = [r for r in normalized if r['run_id'] not in excluded_ids]
    unknown = []
    for r in eligible:
        key = keys_by_id[r['run_id']]
        if key not in available:
            unknown.append(r['run_id'])
        else:
            grouped.setdefault(key,[]).append(r)
    if len(grouped)>8:
        raise ValueError('경로별 상세 비교는 관측 경로 최대 8개 필요')
    details, blockers = [], []
    residuals = []
    weighted = Fraction(0)
    for key, rows in grouped.items():
        if key not in cache:
            cache[key] = select_dummy_path(scenario=scenario,path=available[key],protocol=protocol)
        chosen = cache[key]
        stats = compare_dummy_runs(protocol=protocol,scenario=chosen['scenario'],
                                   plan_token=chosen['plan']['plan_token'],runs=rows)
        details.append(dict(path=available[key], run_ids=[r['run_id'] for r in rows],
                            statistics=stats['statistics'], by_unit=stats['by_unit'], by_turn=stats['by_turn'],
                            coverage_flags=chosen['plan']['coverage_flags']))
        if chosen['plan']['coverage_flags'] or chosen['plan']['predicted_expected'] is None:
            blockers.append(available[key])
        else:
            predicted = Fraction(chosen['plan']['predicted_expected'])
            weighted += predicted*len(rows)
            residuals.extend(Fraction(r['damage'])-predicted for r in rows)
    expected = None
    if not unknown and not blockers and grouped:
        with localcontext() as ctx:
            ctx.prec = 60
            expected = Decimal(weighted.numerator)/weighted.denominator/len(eligible)
    residual_summary = None
    if expected is not None:
        # Paired differences remove between-path level differences from the
        # descriptive spread. No inference that path selection is independent.
        n = len(residuals)
        mean = sum(residuals,Fraction(0))/n
        variance = sum(((r-mean)**2 for r in residuals),Fraction(0))/(n-1) if n>1 else None
        with localcontext() as ctx:
            ctx.prec = 60
            def dec(v):
                return Decimal(v.numerator)/v.denominator
            residual_summary = dict(count=n,mean=dec(mean),minimum=dec(min(residuals)),maximum=dec(max(residuals)),
                                    sample_sd=dec(variance).sqrt() if variance is not None else None,
                                    scope='Paired observed minus path-specific fixed-replay reference; descriptive only.')
    flags = ['automatic_policy_not_modeled','observed_path_frequency_not_forecast']
    if unknown:
        flags.append('unclassified_paths')
    if blockers:
        flags.append('incomplete_path_damage_scope')
    if excluded_ids:
        flags.append('excluded_attempts_present')
    return dict(status='descriptive_only',cohort_token=cohort_token,protocol=dict(protocol),
                coverage_flags=flags,attempt_count=len(runs),excluded_attempts=pooled['excluded_attempts'],
                classified_count=len(eligible)-len(unknown),unclassified_run_ids=unknown,
                path_results=details,statistics=_statistics([r['damage'] for r in eligible],expected),
                conditional_reference_available=expected is not None,paired_path_residuals=residual_summary,calibrated=False,optimizer_changed=False,
                scope='Pooled observed damage includes all eligible attempts. Conditional reference weights fixed-replay means by recorded path counts, not predicted probabilities. Conditioning on an observed path can introduce selection bias; not an automatic-combat mean forecast.')
