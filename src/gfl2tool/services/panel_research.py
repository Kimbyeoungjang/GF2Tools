"""Explicit panel hypotheses, never a production stat or recommendation input."""
from fractions import Fraction

from gf2_account_import.account_panel import read_partial_panel
from gf2_account_import.reference_data import use_snapshot
from .account_reference_bridge import application_snapshot
from .account_v35 import _read_saved_v35
from .panel_calculation import METRICS, observed_number, panel_display_prediction, coverage_summary

# Every scenario opts in to the importer's rank, food absence, oath and
# conditional helix hypotheses. Additional switches are isolated for comparison.
SCENARIOS = {
    'basic': ('기본 가설', {}),
    'weapon': ('기본 + 무기 돌파 영향 없음', {'weapon_no_panel_effect': True}),
    'parts': ('기본 + 미관측 보정 없음', {'absent_calibration_base': True}),
    'keys': ('기본 + 공용키 강화 대체', {'key_overlay': True}),
    'slots': ('기본 + 빈 무기 슬롯 가설', {'assume_absent_slots_empty': True}),
    'core': ('기본 + 미관측 코어 없음', {'assume_absent_core_empty': True}),
    'helix': ('기본 + 첫 헬릭스 미해금 가설', {'assume_first_helix_locked': True}),
    'all': ('전체 가설 (첫 헬릭스 미해금 포함)', {'weapon_no_panel_effect': True, 'absent_calibration_base': True,
                       'key_overlay': True, 'assume_absent_slots_empty': True, 'assume_absent_core_empty': True, 'assume_first_helix_locked': True}),
}
SCENARIOS['without_food_absence'] = ('전체 − 음식 생략 가설', {**SCENARIOS['all'][1], 'keep_food_absence_unknown': True})
SCENARIOS['without_amplification_absence'] = ('전체 − 증폭 생략 가설', {**SCENARIOS['all'][1], 'keep_amplification_absence_unknown': True})
# Leave-one-out comparisons hold every other optional assumption constant.
for _variant, _label, _flag in (
    ('without_weapon', '무기 교정', 'weapon_no_panel_effect'),
    ('without_parts', '부착물 보정', 'absent_calibration_base'),
    ('without_keys', '공용키 강화 대체', 'key_overlay'),
    ('without_slots', '빈 무기 슬롯', 'assume_absent_slots_empty'),
    ('without_core', '미관측 코어 없음', 'assume_absent_core_empty'),
    ('without_helix', '첫 헬릭스 미해금', 'assume_first_helix_locked'),
):
    SCENARIOS[_variant] = (f'전체 − {_label} 가설', {**SCENARIOS['all'][1], _flag: False})
SCENARIOS['without_rank_rule'] = ('전체 − 인형 돌파 가설', {**SCENARIOS['all'][1], 'keep_rank_rule_unknown': True})
SCENARIOS['without_oath_flag'] = ('전체 − 결약 플래그 가설', {**SCENARIOS['all'][1], 'keep_oath_flag_unknown': True})
SCENARIOS['without_helix_gate'] = ('전체 − 헬릭스 생략 가설 전체', {**SCENARIOS['all'][1], 'assume_first_helix_locked': False, 'keep_helix_gate_unknown': True})


def scenario_assumptions(variant):
    name, options = SCENARIOS[variant]
    food = '음식 생략 미확인 유지' if options.get('keep_food_absence_unknown') else '음식 생략=0 가설'
    amp = '증폭 생략 미확인 유지' if options.get('keep_amplification_absence_unknown') else '증폭 생략=1단계 가설'
    rank = '인형 돌파 미확인 유지' if options.get('keep_rank_rule_unknown') else '인형 돌파 영향 없음 가설'
    oath = '결약 플래그 단독 추정 제외' if options.get('keep_oath_flag_unknown') else '결약 플래그 가설'
    helix = '헬릭스 생략 미확인 유지' if options.get('keep_helix_gate_unknown') else '헬릭스 레벨 제한 가설'
    return f'{name} · {rank} · {oath} · {helix} · {food} · {amp}'


def _read_research(path, data_root, variant):
    snapshot, digest = application_snapshot(path, data_root)
    identity = snapshot.sha256
    with use_snapshot(snapshot):
        result = read_partial_panel(path, scenario=True, **SCENARIOS[variant][1])
    if result['bundle_sha256'] != digest or result['confirmed_final_values'] != 0:
        raise ValueError('연구 원본 불일치')
    return result, identity


def _terms(metric):
    if 'base' in metric:
        return {(section, source): term for section, terms in (
            ('base', metric['base']['terms']), ('bonus_pp', metric['bonus_pp']['terms']),
            ('emblem', {'emblem': metric['emblem']})) for source, term in terms.items()}
    return {('direct', source): term for source, term in metric['terms'].items()}


def _value(term):
    return None if term['value'] is None else Fraction(term['value'])


class PanelResearch:
    @classmethod
    def from_repo(cls, repo, panel, variant):
        if variant not in SCENARIOS:
            raise ValueError('지원하지 않는 연구 가설')
        loaded = _read_saved_v35(repo, lambda path, root: _read_research(path, root, variant),
                                 cache_key='research:' + variant)
        if loaded is None:
            raise ValueError('최신 계정 백업을 다시 불러오세요.')
        result, identity = loaded
        if result['bundle_sha256'] != panel.bundle_sha256 or identity != panel.reference_data['sha256']:
            raise ValueError('계정이 변경되었습니다. 다시 불러오세요.')
        return cls(panel, result, variant)

    def __init__(self, panel, result, variant):
        if variant not in SCENARIOS or result['mode'] != 'explicit_scenario' or result['confirmed_final_values'] != 0:
            raise ValueError('연구 가설 모드 불일치')
        if result['bundle_sha256'] != panel.bundle_sha256:
            raise ValueError('연구 원본 불일치')
        options = result['options']
        if not options.get('scenario') or not options.get('round_each_affix') or any(
            bool(options.get(k)) != bool(SCENARIOS[variant][1].get(k)) for k in
            ('weapon_no_panel_effect', 'absent_calibration_base', 'key_overlay', 'assume_absent_slots_empty', 'assume_absent_core_empty', 'assume_first_helix_locked', 'keep_food_absence_unknown', 'keep_amplification_absence_unknown', 'keep_rank_rule_unknown', 'keep_oath_flag_unknown', 'keep_helix_gate_unknown')):
            raise ValueError('연구 가설 설정 불일치')
        if set(result['private_results']) != set(panel.results):
            raise ValueError('연구 인형 목록 불일치')
        self.panel, self.result, self.variant = panel, result, variant

    def coverage(self, doll_id=None):
        return coverage_summary(self.result['private_results'], doll_id)

    def compare(self, doll_id, name, *, observed=None, display_mode='overview'):
        if name not in METRICS:
            raise ValueError('지원하지 않는 능력치')
        if display_mode not in ('detail', 'overview'):
            raise ValueError('지원하지 않는 실측 화면 유형')
        actual = observed_number(observed)
        original = self.panel.results[doll_id]['metrics'][name]
        scenario = self.result['private_results'][doll_id]['metrics'][name]
        before, after = _terms(original), _terms(scenario)
        if set(before) != set(after):
            raise ValueError('연구 구성 요소 불일치')
        changes = []
        for key, term in after.items():
            a, b = _value(before[key]), _value(term)
            if a != b or before[key]['basis'] != term['basis'] or before[key]['blockers'] != term['blockers']:
                changes.append({'key': key, 'before': a, 'after': b, 'basis': term['basis'],
                                'blockers': tuple(term['blockers'])})
        modeled = scenario.get('modeled_total') if 'base' in scenario else scenario['value']
        sums = {}
        for group in dict.fromkeys(k[0] for k in after):
            values = [_value(t) for k, t in after.items() if k[0] == group]
            sums[group] = {'subtotal': sum((v for v in values if v is not None), Fraction(0)),
                           'complete': None not in values}
        remaining = [{'key': key, 'blockers': tuple(t['blockers'])} for key, t in after.items() if _value(t) is None]
        modeled = None if modeled is None else Fraction(modeled)
        predicted = panel_display_prediction(modeled, display_mode) if 'base' in scenario else modeled
        return {'changes': changes, 'before_missing': sum(_value(t) is None for t in before.values()),
                'after_missing': len(remaining), 'remaining': remaining, 'groups': sums,
                'modeled': modeled, 'predicted': predicted, 'observed': actual, 'display_mode': display_mode,
                'residual': None if actual is None or predicted is None else actual - predicted,
                'rules': tuple(scenario['unresolved_rules']), 'confirmed': False}


def formula_candidates(groups, observed=None, *, display_mode='overview'):
    """Compare explicit flat-bonus order and selected display rounding, exact rationals.

    Incomplete inputs are not imputed; critical metrics are not primary stats.
    Residual is measured minus candidate (same sign as the existing panel UI).
    """
    if display_mode not in ('detail', 'overview'):
        raise ValueError('지원하지 않는 실측 화면 유형')
    if set(groups) != {'base', 'bonus_pp', 'emblem'} or not all(v['complete'] for v in groups.values()):
        return ()
    base, bonus, emblem = (Fraction(groups[k]['subtotal']) for k in ('base', 'bonus_pp', 'emblem'))
    ratio = 1 + bonus / 100
    result = []
    for position, value in (('after_percent', base * ratio + emblem), ('inside_percent', (base + emblem) * ratio)):
        for rounding, prediction in (('none', value), ('hundredths' if display_mode == 'detail' else 'ceil',
                                                        panel_display_prediction(value, display_mode))):
            result.append({'position': position, 'rounding': rounding, 'prediction': prediction,
                           'residual': None if observed is None else Fraction(observed) - prediction})
    return tuple(result)
