"""Bounded, offline contrasts of explicit hypotheses under one counter window.

A contrast is not a causal identification, fit, or certification of game rules.
"""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations

from ..._version import __version__
from .acid_dummy_validation import prepare_acid_dummy_plan, compare_acid_dummy_runs
from .dummy_validation import _text, _token
from .receipts import _shape

MAX_VARIANTS = 8
_AXES = ('nominal_defense', 'acid_timing', 'death_snapshot', 'terrain_boundary')


def _variants(scenario, variants):
    if not isinstance(scenario, dict) or not isinstance(scenario.get('config'), dict):
        raise ValueError('공통 연구 시나리오 필요')
    if 'research_modes' in scenario['config']:
        raise ValueError('공통 시나리오에서 연구 모드 분리 필요')
    if not isinstance(scenario.get('alternatives'), list) or len(scenario['alternatives']) != 1:
        raise ValueError('가설 비교에는 단일 공통 선언 경로 필요')
    if not isinstance(variants, list) or not 1 <= len(variants) <= MAX_VARIANTS:
        raise ValueError('연구 가설 1~8개 필요')
    names, signatures = set(), set()
    axes = None
    result = []
    for row in variants:
        _shape(row, ('label', 'research_modes'))
        name = _text(row['label'])
        modes = row['research_modes']
        if not isinstance(modes, dict) or set(modes)-set(_AXES) or any(type(v) is not str for v in modes.values()):
            raise ValueError('연구 가설 모드 오류')
        if axes is None:
            axes = set(modes)
        if set(modes) != axes:
            raise ValueError('모든 가설에서 동일한 비교 모드 축 필요')
        signature = tuple(sorted(modes.items()))
        if name in names or signature in signatures:
            raise ValueError('중복 가설 이름 또는 모드')
        names.add(name)
        signatures.add(signature)
        case = deepcopy(scenario)
        if modes:
            case['config']['research_modes'] = dict(modes)
        result.append((name, dict(modes), case))
    return result


def _mass(model):
    if not model['complete'] or not model.get('receipt_filter_present', True):
        return None
    masses = {r['damage']: Fraction(r['probability']) for r in model['outcomes']}
    if len(masses) != len(model['outcomes']) or sum(masses.values()) != 1:
        raise ValueError('가설 비교 확률 분포 오류')
    return masses


def _diagnostics(plans):
    candidates, groups, excluded = [], {}, []
    for variant in plans:
        for model in variant['plan']['pairs'][0]['models']:
            cid = len(candidates)+1
            axes = dict(variant['research_modes'], formula=model['model'], break_timing=model['break_timing'])
            mass = _mass(model)
            entry = dict(candidate_id=cid, variant=variant['label'], axes=axes,
                         complete=model['complete'], complete_probability=model['complete_probability'],
                         expected=model['expected'] if mass is not None else None)
            if 'nominal_defense_research' in model:
                entry['nominal_defense_research'] = model['nominal_defense_research']
                entry['nominal_defense_states'] = model['nominal_defense_states']
            if mass is None:
                excluded.append(dict(candidate_id=cid, reason='incomplete_model' if not model['complete'] else 'missing_receipt_scope'))
            else:
                if 'nominal_effect_states' in model:
                    entry['nominal_effect_states'] = model['nominal_effect_states']
                signature = tuple(sorted(mass.items()))
                groups.setdefault(signature, []).append(cid)
                if 'observed_minus_predicted' in model:
                    error = model['observed_minus_predicted']
                    entry.update(absolute_mean_error=str(abs(Fraction(error))) if error is not None else None,
                                 outside_conditional_support_run_ids=model['outside_conditional_support_run_ids'],
                                 checked_count=model['checked_count'])
            candidates.append((entry, mass, model))
    contrasts = []
    for (a, am, ar), (b, bm, br) in combinations(candidates, 2):
        if am is None or bm is None:
            continue
        changed = [axis for axis in a['axes'] if a['axes'][axis] != b['axes'][axis]]
        if len(changed) != 1:
            continue
        delta = Fraction(b['expected'])-Fraction(a['expected'])
        tv = sum((abs(am.get(d,0)-bm.get(d,0)) for d in am.keys() | bm.keys()), Fraction(0))/2
        row = dict(left=a['candidate_id'], right=b['candidate_id'], changed_axis=changed[0],
                   expected_delta=str(delta), total_variation=str(tv),
                   same_mean=delta==0, same_distribution=tv==0,
                   left_only_damage=sorted(am.keys()-bm.keys()), right_only_damage=sorted(bm.keys()-am.keys()))
        # RC464 source groups are disjoint within this axis; don't add across axes.
        if 'receipt_breakdown' in ar and 'receipt_breakdown' in br:
            left = {r['value']: Fraction(r['expected']) for r in ar['receipt_breakdown']['source']}
            right = {r['value']: Fraction(r['expected']) for r in br['receipt_breakdown']['source']}
            row['whole_battle_source_deltas'] = [dict(source=k, expected_delta=str(right.get(k,0)-left.get(k,0)))
                for k in sorted(left.keys() | right.keys()) if left.get(k,0)!=right.get(k,0)]
        contrasts.append(row)
    return dict(candidates=[a for a,_,_ in candidates], excluded_candidates=excluded,
                distribution_groups=[dict(candidate_ids=ids, outcomes=[dict(damage=d,probability=str(p)) for d,p in signature])
                                     for signature,ids in groups.items()], one_axis_contrasts=contrasts,
                rule_identified=False, calibration_performed=False)


def _suite(*, protocol, scenario, variants, plan_token=None, raw_csv=None):
    cases = _variants(scenario, variants)
    token = _token(protocol, dict(scenario=scenario, variants=variants, kind='acid_hypotheses'))
    comparing = raw_csv is not None
    if comparing and token != plan_token:
        raise ValueError('가설 비교 계획 토큰 불일치')
    plans = []
    for label, modes, case in cases:
        if comparing:
            # Recompute from original conditions, never trust supplied predictions.
            # The common CSV is interpreted separately under each conditional hypothesis.
            plan = compare_acid_dummy_runs(protocol=protocol, scenario=case,
                                           plan_token=_token(protocol,case), raw_csv=raw_csv)
        else:
            plan = prepare_acid_dummy_plan(protocol=protocol, scenario=case)
        plans.append(dict(label=label,research_modes=modes,plan=plan))
    result = dict(plan_token=token, model_version=__version__, protocol=deepcopy(protocol),
                  variants=plans, **_diagnostics(plans),
                  scope='Conditional contrasts only. Shared observations are not independent evidence for each candidate; no automatic policy or rule identified.',
                  optimizer_changed=False)
    if comparing:
        result['observed'] = deepcopy(plans[0]['plan']['observed'])
        result['coverage_flags'] = sorted({f for p in plans for f in p['plan']['coverage_flags']})
    return result


def prepare_acid_hypothesis_plan(*, protocol, scenario, variants):
    return _suite(protocol=protocol,scenario=scenario,variants=variants)


def compare_acid_hypothesis_runs(*, protocol, scenario, variants, plan_token, raw_csv):
    if not isinstance(raw_csv, bytes):
        raise ValueError('실측 CSV 바이트 필요')
    return _suite(protocol=protocol,scenario=scenario,variants=variants,plan_token=plan_token,raw_csv=raw_csv)
