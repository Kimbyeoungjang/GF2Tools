"""Exact fixed-replay critical moments, conditional on an explicit hypothesis.

Separate groups are independent *only in this hypothetical calculation*. The
Makiatto second hit depends on the first; use the joint outcomes rather than
adding its marginal variance as though it were independent.
"""
from decimal import Decimal, localcontext
from fractions import Fraction


def _outcomes(normal, critical, p):
    p = Fraction(p)
    return [(Fraction(normal), 1-p), (Fraction(critical), p)]


def _critical_groups(rows):
    if any(r['expected_damage'] is None for r in rows):
        return None
    grouped = []
    paired = {r['first_hit']:r for r in rows if r['conditional_critical']}
    paired_seconds = {r['occurrence'] for r in paired.values()}
    if len(paired) != sum(r['conditional_critical'] for r in rows):
        raise RuntimeError('치명 연계 원인 중복')
    seen_pairs = set()
    for r in rows:
        if r['occurrence'] in paired_seconds:
            continue
        p = Fraction(r['critical_probability'])
        if r['occurrence'] not in paired:
            grouped.append(_outcomes(r['normal_hit'], r['critical_hit'], p))
            continue
        second = paired[r['occurrence']]
        b = second['critical_branches']
        if p != Fraction(b['first_critical_probability']):
            raise RuntimeError('치명 연계 원인 확률 불일치')
        joint = []
        for first, p_first, suffix in ((r['normal_hit'], 1-p, 'normal'), (r['critical_hit'], p, 'critical')):
            hit = b[f'if_first_{suffix}']
            for value, prob in _outcomes(hit['normal_hit'], hit['critical_hit'], b[f'if_first_{suffix}_probability']):
                joint.append((Fraction(first)+value, p_first*prob))
        grouped.append(joint)
        seen_pairs.add(r['occurrence'])
    if seen_pairs != set(paired):
        raise RuntimeError('치명 연계 원인 타격 누락')
    return grouped, paired


def critical_only_hypothesis(rows):
    result = _critical_groups(rows)
    if result is None:
        return dict(status='missing_damage', expected=None, variance=None, standard_deviation=None,
                    minimum_outcome=None, maximum_outcome=None)
    grouped, paired = result
    mean, variance, lower, upper = Fraction(0), Fraction(0), Fraction(0), Fraction(0)
    for group in grouped:
        positive = [v for v,p in group if p>0]
        mu = sum((v*p for v,p in group), Fraction(0))
        mean += mu
        variance += sum(((v-mu)**2*p for v,p in group), Fraction(0))
        lower += min(positive)
        upper += max(positive)
    if mean != sum((Fraction(r['expected_damage']) for r in rows), Fraction(0)):
        raise RuntimeError('치명 가설과 기존 기대 피해 불일치')
    with localcontext() as ctx:
        ctx.prec = 256
        mu = Decimal(mean.numerator)/mean.denominator
        var = Decimal(variance.numerator)/variance.denominator
        ctx.prec = 60
        sd = var.sqrt()
    return dict(status='hypothetical_independent_groups', expected=mu, variance=var, standard_deviation=sd,
                minimum_outcome=int(lower), maximum_outcome=int(upper),
                independent_groups=len(grouped), conditional_pairs=len(paired),
                scope='Fixed replay and fixed noncritical conditions only; distinct groups assumed independent. Not actual automatic-battle variance or a confidence interval.')


MAX_DISTRIBUTION_STATES = 4096
MAX_DISTRIBUTION_WORK = 100000


def critical_outcome_distribution(rows):
    """Exact bounded convolution; never approximate or truncate probability mass."""
    result = _critical_groups(rows)
    scope = 'Fixed replay, independent distinct critical groups hypothesis; not an auto-battle forecast.'
    if result is None or not rows:
        return dict(status='missing_damage' if rows else 'no_attack', outcomes=None, scope=scope)
    grouped, _ = result
    masses = {Fraction(0): Fraction(1)}
    work = 0
    for group in grouped:
        positive = {}
        for damage, probability in group:
            if probability > 0:
                positive[damage] = positive.get(damage, Fraction(0)) + probability
        work += len(masses)*len(positive)
        if work > MAX_DISTRIBUTION_WORK:
            return dict(status='budget_exceeded', outcomes=None, scope=scope)
        updated = {}
        for before, weight in masses.items():
            for damage, probability in positive.items():
                total = before+damage
                updated[total] = updated.get(total, Fraction(0))+weight*probability
                if len(updated)>MAX_DISTRIBUTION_STATES:
                    return dict(status='budget_exceeded', outcomes=None, scope=scope)
        masses = updated
    if sum(masses.values()) != 1 or any(v.denominator != 1 for v in masses):
        raise RuntimeError('치명 분포 피해 또는 확률 합계 오류')
    return dict(status='complete_hypothesis', state_count=len(masses),
                outcomes=[dict(damage=int(v), probability_numerator=p.numerator, probability_denominator=p.denominator)
                          for v,p in sorted(masses.items())], scope=scope)
