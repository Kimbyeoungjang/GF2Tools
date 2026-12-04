"""Offline release audit; observations are manual, never promoted to game truth."""
from collections import Counter
from fractions import Fraction
from math import floor, ceil

from .panel_calculation import METRICS, observed_number, panel_display_prediction

FIELDS = ('bundle_sha256', 'reference_sha256', 'doll_id', 'metric', 'screen', 'observed')
PRIMARY = ('attack', 'defense', 'hp')
SCREENS = ('detail', 'overview')


def template_rows(panel):
    """Local-only rows. No predicted values, to avoid biasing transcription."""
    for did in panel.doll_ids:
        for metric in METRICS:
            for screen in SCREENS if metric in PRIMARY else ('detail',):
                yield dict(zip(FIELDS, (panel.bundle_sha256, panel.reference_data['sha256'],
                                        str(did), metric, screen, ''), strict=True))


def _observations(panel, rows):
    allowed = {(r['doll_id'], r['metric'], r['screen']) for r in template_rows(panel)}
    result = {}
    for row in rows:
        if set(row) != set(FIELDS) or any(not isinstance(v, str) for v in row.values()):
            raise ValueError('관측 CSV 열 또는 행 형식 오류')
        if (row['bundle_sha256'], row['reference_sha256']) != (panel.bundle_sha256, panel.reference_data['sha256']):
            raise ValueError('관측 CSV와 계정/참조 원본 불일치')
        key = (row['doll_id'], row['metric'], row['screen'])
        if key not in allowed or key in result:
            raise ValueError('관측 CSV 대상 또는 중복 행 오류')
        actual = observed_number(row['observed'])
        if actual is not None:
            scale = 1 if key[2] == 'overview' else 100 if key[1] in PRIMARY else None
            if scale is not None and (actual * scale).denominator != 1:
                raise ValueError('관측 화면의 표시 자릿수 오류')
        result[key] = actual
    return result


def audit_panel(panel, rows=()):
    """Return shareable counts and separate private per-stat evidence rows.

    Exact arithmetic vs display rounding are distinguished. A match is only
    a match against a manually transcribed screen, not authentication.
    """
    observations = _observations(panel, rows)
    coverage, outcomes, blockers = Counter(), Counter(), Counter()
    by_metric = {m: {'coverage': Counter(), 'observations': Counter()} for m in METRICS}
    private = []
    for did in panel.doll_ids:
        for metric in METRICS:
            present = metric in panel.results[did]['metrics']
            calc = (panel.calculated_combat_metric(did, metric) if present else
                    dict(status='missing_panel', exact=None))
            status, exact = calc['status'], calc['exact']
            coverage[status] += 1
            by_metric[metric]['coverage'][status] += 1
            if present and status != 'calculated':
                detail = panel.metric(did, metric, display_mode='detail')
                for source in {f'{section}:{name}' for section, name in detail['remaining']}:
                    blockers[source] += 1
                for rule in set(detail['rules']):
                    blockers[f'rule:{rule}'] += 1
            for screen in SCREENS if metric in PRIMARY else ('detail',):
                actual = observations.get((str(did), metric, screen))
                candidates = []
                if exact is not None:
                    exact = Fraction(exact)
                    predicted = panel_display_prediction(exact, screen) if metric in PRIMARY else exact
                    candidates = [predicted]
                    if metric in PRIMARY and screen == 'detail' and (exact*100).denominator == 2:
                        candidates = [Fraction(floor(exact*100),100), Fraction(ceil(exact*100),100)]
                if actual is None:
                    outcome = 'not_observed'
                elif not candidates:
                    outcome = 'blocked'
                elif actual not in candidates:
                    outcome = 'mismatch'
                elif len(candidates) > 1:
                    outcome = 'tie_candidate_match'
                else:
                    outcome = 'match'
                outcomes[outcome] += 1
                by_metric[metric]['observations'][outcome] += 1
                private.append(dict(doll_id=did, metric=metric, screen=screen, calculation=status,
                                    exact=exact, candidates=candidates, observed=actual, outcome=outcome))
    return ({'schema': 'gf2-panel-release-audit-1', 'scope': 'manual observation comparison; not game certification',
             'coverage': dict(coverage), 'observations': dict(outcomes), 'by_metric': by_metric,
             'missing_terms_and_rules': dict(blockers), 'confirmed_final_values': 0}, private)
