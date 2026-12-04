"""Read-only account panel breakdown and explicit what-if calculations.

Display complete R29 calculations separately from research scenarios and
individual game-screen verification. Never substitute zero for absent evidence.
"""
from __future__ import annotations

from fractions import Fraction
from decimal import Decimal, localcontext
from math import ceil, floor
import re

VALIDATED_PANEL_REFERENCE = '9ade73e743e74185d8de9fa71124e2a30235b18060c4dde0d309630d4d0aa3f2'

METRICS = {'attack': '공격력', 'defense': '방어력', 'hp': '체력',
           'crit_pp': '치명타', 'crit_damage_pp': '치명타 피해'}
SOURCES = {'doll': '인형·승급', 'weapon': '무기', 'helix': '뉴럴 헬릭스',
           'keys': '키', 'parts': '부착물', 'affinity': '결합도',
           'remolding': '리몰딩 코어 성장', 'management': '관리실', 'food': '음식',
           'oath': '결약', 'cooperation': '협동대열', 'emblem': '엠블럼'}
SECTIONS = {'base': '고정값', 'bonus_pp': '보너스 (%p)', 'emblem': '최종 가산', 'direct': '수치 (%p)'}
RULES = {'rank_panel_effect_unverified': '인형 돌파 적용 규칙 미검증',
         'weapon_calibration_unverified': '무기 교정 상태 또는 적용 규칙 미확인',
         'rank_state_unavailable': '돌파 상태 미확인'}
_USER_NUMBER = re.compile(r'[+-]?[0-9]{1,9}(?:\.[0-9]{1,6})?\Z')


def input_number(value):
    if not isinstance(value, str) or not _USER_NUMBER.fullmatch(value.strip()):
        raise ValueError('숫자를 입력하세요 (소수점 이하 최대 6자리).')
    return Fraction(value.strip())


def observed_number(value):
    """Blank measurements are optional; reject negative or malformed values."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    actual = input_number(value)
    if actual < 0:
        raise ValueError('게임 표시 수치는 음수일 수 없습니다.')
    return actual


def display_number(value):
    if value is None:
        return '미확인'
    n = Fraction(value)
    if n.denominator == 1:
        return f'{n.numerator:,}'
    with localcontext() as ctx:
        ctx.prec = 32
        rounded = (Decimal(n.numerator) / Decimal(n.denominator)).quantize(Decimal('0.000001'))
    text = format(rounded, ',f').rstrip('0').rstrip('.')
    return text if Fraction(rounded) == n else f'≈{text}'


def panel_display_prediction(value, mode):
    """Research display candidates: detailed hundredths or overview ceiling.

    The detailed tie convention is a candidate, not an established game rule.
    No intermediate component is rounded by this function.
    """
    if mode not in ('detail', 'overview'):
        raise ValueError('지원하지 않는 실측 화면 유형')
    if value is None:
        return None
    value = Fraction(value)
    if mode == 'overview':
        return Fraction(ceil(value))
    rounded = Fraction(floor(abs(value) * 100 + Fraction(1, 2)), 100)
    return -rounded if value < 0 else rounded


def coverage_summary(results, doll_id=None):
    """Separate complete sums from unresolved application rules, never certify a stat."""
    dolls = results.values() if doll_id is None else (results[doll_id],)
    counts = {'total': 0, 'incomplete': 0, 'rule_unresolved': 0, 'candidate': 0}
    for doll in dolls:
        for name in METRICS:
            metric = doll['metrics'].get(name)
            counts['total'] += 1
            modeled = None if metric is None else metric.get('modeled_total') if 'base' in metric else metric['value']
            status = 'incomplete' if modeled is None else 'rule_unresolved' if metric['unresolved_rules'] else 'candidate'
            counts[status] += 1
    return counts


def modeled_range(rows, primary):
    """Outer interval of the existing candidate formula, not an engine bound.

    Every unknown term must have an explicit static interval.  Correlations
    between components are not assumed; corners remain conservative.
    """
    if not any(row['value'] is None for row in rows):
        return None
    sums = {}
    for row in rows:
        value = row['value']
        bounds = (value, value) if value is not None else row.get('candidate_range')
        if bounds is None:
            return None
        lo, hi = map(Fraction, bounds)
        if lo > hi:
            raise ValueError('잘못된 참고 범위')
        a, b = sums.get(row['section'], (Fraction(0), Fraction(0)))
        sums[row['section']] = (a + lo, b + hi)
    if not primary:
        return sums['direct']
    products = [b * (1 + r / 100) for b in sums['base'] for r in sums['bonus_pp']]
    return (min(products) + sums['emblem'][0], max(products) + sums['emblem'][1])


class AccountPanel:
    @classmethod
    def from_repo(cls, repo):
        from .account_v35 import read_saved_v35
        session = read_saved_v35(repo)
        return None if session is None else cls(session)

    def __init__(self, session):
        panel = session['panel']
        if panel['schema'] != 'gf2-partial-panel-1' or panel['bundle_sha256'] != session['bundle_sha256']:
            raise ValueError('계정 능력치 원본 불일치')
        if panel['mode'] != 'partial_no_opt_in_scenarios' or panel['confirmed_final_values'] != 0:
            raise ValueError('지원하지 않는 능력치 계산 모드')
        if any(panel['options'].get(k) for k in ('scenario', 'key_overlay', 'weapon_no_panel_effect',
                                                'absent_calibration_base', 'assume_absent_slots_empty', 'assume_absent_core_empty',
                                                'assume_first_helix_locked', 'keep_food_absence_unknown', 'keep_amplification_absence_unknown',
                                                'keep_rank_rule_unknown', 'keep_oath_flag_unknown', 'keep_helix_gate_unknown')):
            raise ValueError('기본 계산에 가상 조건이 포함되었습니다.')
        self.round_each_affix = panel['options'].get('round_each_affix') is True
        self.bundle_sha256 = session['bundle_sha256']
        self.results = panel['private_results']
        self.reference_data = dict(session['reference_data'])
        self.sidecar_status = dict(session['sidecar_status'])
        self.doll_ids = tuple(sorted(self.results))

    def coverage(self, doll_id=None):
        return coverage_summary(self.results, doll_id)

    def verified_metric(self, doll_id, name):
        """Production-facing result. The current importer has no certified totals.

        Completeness, a matching observation, and static reference intervals
        do not certify the game formula. Keep research arithmetic separate;
        no override or assumption is accepted by this interface.
        """
        if name not in METRICS:
            raise ValueError('지원하지 않는 능력치')
        self.results[doll_id]['metrics'][name]
        return {'value': None, 'status': 'not_verified', 'confirmed': False}

    def calculated_metric(self, doll_id, name):
        """Complete default projection using the screen-corroborated R29 formula.

        This is not individual screen verification; do not use a rounded
        display value as an optimizer input. Reviewed core growth is already rounded by the importer;
        unreviewed fractional terms remain blocked.
        """
        if name not in METRICS:
            raise ValueError('지원하지 않는 능력치')
        metric = self.results[doll_id]['metrics'][name]
        def unavailable(reason):
            return {'value': None, 'exact': None, 'status': reason, 'confirmed': False}
        if (self.reference_data.get('sha256') != VALIDATED_PANEL_REFERENCE
                or not self.round_each_affix
                or self.sidecar_status.get('panel_state') != 'valid'
                or self.sidecar_status.get('equipment_state') != 'valid'):
            return unavailable('reference_or_state_unverified')
        result = self.metric(doll_id, name, display_mode='detail')
        if result['remaining'] or result['rules'] or result['modeled'] is None:
            return unavailable('incomplete')
        if name in ('attack', 'defense', 'hp'):
            core = metric['base']['terms'].get('remolding')
            if core is None:
                return unavailable('incomplete')
            if core['value'] is None or Fraction(core['value']).denominator != 1:
                return unavailable('core_rounding_unverified')
        # At exact half-hundredths the game's tie rule is not yet resolved.
        if name in ('attack', 'defense', 'hp') and (result['modeled'] * 100).denominator == 2:
            return unavailable('display_tie_unverified')
        return {'value': result['predicted'], 'exact': result['modeled'],
                'status': 'calculated', 'confirmed': False}

    def calculated_combat_metric(self, doll_id, name):
        """Exact research-model input, independent of display tie convention.

        Only the final two-decimal display tie is waived. Intermediate core
        rounding, incomplete terms and reference/sidecar guards remain strict.
        This does not assert which internal precision the game actually uses.
        """
        result = self.calculated_metric(doll_id, name)
        if result['status'] != 'display_tie_unverified':
            return result
        exact = self.metric(doll_id, name, display_mode='detail')['modeled']
        return dict(value=None, exact=exact, status='calculated', confirmed=False,
                    display_status='display_tie_unverified')

    def core_rounding_sensitivity(self, doll_id, name, *, observed=None, display_mode='detail'):
        """Compare only three explicit intermediate-core hypotheses; never certify.

        A matching display may eliminate these alternatives, not other formulas.
        No mutation, panel override, or optimizer input is produced.
        """
        if name not in ('attack', 'defense', 'hp'):
            raise ValueError('코어 성장 능력치만 비교 가능')
        status = self.calculated_metric(doll_id, name)['status']
        if status not in ('core_rounding_unverified', 'calculated', 'display_tie_unverified'):
            return dict(status=status, candidates=[], confirmed=False)
        metric = self.metric(doll_id, name, observed=observed, display_mode=display_mode)
        core_term = self.results[doll_id]['metrics'][name]['base']['terms']['remolding']
        applied = core_term['value']
        if applied is None:
            return dict(status='incomplete', candidates=[], confirmed=False)
        applied = Fraction(applied)
        core = Fraction(core_term.get('raw_growth', applied))
        factor = 1 + metric['groups']['bonus_pp']['subtotal']/100
        candidates = []
        for rule, value in (('floor', Fraction(floor(core))), ('exact', core), ('ceil', Fraction(ceil(core)))):
            total = metric['modeled'] + (value-applied)*factor
            predicted = panel_display_prediction(total, display_mode)
            # Half-hundredths can also round to the adjacent lower display.
            displays = {predicted}
            if display_mode == 'detail' and (total*100).denominator == 2:
                displays.add(Fraction(floor(total*100),100))
                displays.add(Fraction(ceil(total*100),100))
            candidates.append(dict(rule=rule, core=value, exact=total,
                                   display_candidates=sorted(displays),
                                   matches_observed=None if metric['observed'] is None else metric['observed'] in displays))
        return dict(status='research_only', raw_core=core, candidates=candidates,
                    exact_min=min(r['exact'] for r in candidates), exact_max=max(r['exact'] for r in candidates),
                    confirmed=False)

    def metric(self, doll_id, name, *, overrides=None, observed=None, display_mode='overview'):
        if display_mode not in ('detail', 'overview'):
            raise ValueError('지원하지 않는 실측 화면 유형')
        if name not in METRICS:
            raise ValueError('지원하지 않는 능력치')
        metric = self.results[doll_id]['metrics'][name]
        primary = name in ('attack', 'defense', 'hp')
        groups = ({'base': metric['base']['terms'], 'bonus_pp': metric['bonus_pp']['terms'],
                   'emblem': {'emblem': metric['emblem']}} if primary else {'direct': metric['terms']})
        overrides = {} if overrides is None else dict(overrides)
        missing = {(group, source) for group, terms in groups.items() for source, term in terms.items()
                   if term['value'] is None}
        if set(overrides) - missing:
            raise ValueError('미확인 항목만 가상 입력할 수 있습니다.')
        overrides = {k: input_number(v) for k, v in overrides.items()}
        rows = []
        sums = {}
        remaining = []
        for group, terms in groups.items():
            subtotal = Fraction(0)
            incomplete = False
            for source, term in terms.items():
                key = (group, source)
                supplied = key in overrides
                value = overrides[key] if supplied else (None if term['value'] is None else Fraction(term['value']))
                if value is None:
                    incomplete = True
                    remaining.append(key)
                else:
                    subtotal += value
                rows.append({'key': key, 'source': source, 'section': group, 'value': value,
                             'status': 'manual' if supplied else 'unresolved' if value is None else 'candidate',
                             'basis': term['basis'], 'blockers': tuple(term['blockers']),
                             'candidate_range': tuple(map(Fraction, term['candidate_range']))
                             if value is None and 'candidate_range' in term else None})
            sums[group] = {'subtotal': subtotal, 'complete': not incomplete}
        modeled = None
        if not remaining:
            if primary:
                modeled = sums['base']['subtotal'] * (1 + sums['bonus_pp']['subtotal'] / 100) + sums['emblem']['subtotal']
            else:
                modeled = sums['direct']['subtotal']
        # No guessed rounding for percentage metrics. Display modes are
        # separate candidates; neither changes the modeled total.
        predicted = panel_display_prediction(modeled, display_mode) if primary else modeled
        actual = observed_number(observed)
        return {'rows': rows, 'groups': sums, 'missing': tuple(sorted(missing)),
                'remaining': tuple(remaining), 'rules': tuple(metric['unresolved_rules']),
                'modeled': modeled, 'modeled_range': modeled_range(rows, primary), 'predicted': predicted, 'observed': actual, 'display_mode': display_mode,
                'residual': None if actual is None or predicted is None else actual - predicted,
                'status': 'incomplete' if remaining else 'scenario' if overrides else 'rule_unresolved' if metric['unresolved_rules'] else 'candidate',
                'manual_count': len(overrides), 'confirmed': False}

    def auxiliary(self, doll_id):
        # Base-only movement/stability references, not total panel values.
        return dict(self.results[doll_id].get('base_auxiliary_panel') or {})
