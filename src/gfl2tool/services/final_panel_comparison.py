"""Read-only five-stat comparison of an already selected static loadout.

Reprice only changed categories against the same capture-bound panel. Unknown
non-target values do not participate in the solver or become zero.
"""
from fractions import Fraction as F

from .final_panel_keys import FIELDS
from .final_panel_parts import FLAT
from .panel_calculation import VALIDATED_PANEL_REFERENCE, METRICS, display_number
from .formation_attachment_optimizer import AssignmentCancelled


STATUS_LABELS = {
    'calculated': '계산값', 'unchanged': '장비 변경 없음',
    'missing_panel': '계정 능력치 없음', 'incomplete': '패널 구성 또는 규칙 미확인',
    'reference_or_state_unverified': '원본 상태 미검증',
    'core_rounding_unverified': '코어 성장 적용 미확인',
    'unknown_equipment': '장비 능력치 미확인', 'component_mismatch': '기존 장비와 패널 불일치',
}


def attach_panel_comparison(engine, panel, baseline, result, *, should_cancel=None):
    """Return a new result with independently repriced metrics, never change inputs."""
    from .final_panel_weapons import weapon_properties

    def check():
        if should_cancel and should_cancel():
            raise AssignmentCancelled('계산 취소')

    check()
    if (result['binding'] != engine._binding() or engine.identity != VALIDATED_PANEL_REFERENCE
            or panel.bundle_sha256 != engine.digest or panel.reference_data.get('sha256') != engine.identity):
        raise ValueError('능력치 비교 원본 불일치')
    before, after = engine.validate(baseline), engine.validate(result['loadouts'])
    if before != engine.current() or set(before) != set(after):
        raise ValueError('능력치 비교 장착 원본 불일치')
    cache = {}

    def props(kind, uid):
        key = (kind, uid)
        if key not in cache:
            if kind == 'weapon':
                cache[key] = weapon_properties(engine, uid)
            elif kind == 'parts':
                cache[key] = engine.part_contributions(uid, hypotheses=False)
            else:
                cache[key] = engine.key_contributions(uid, hypotheses=False)
        return cache[key]

    def contribution(kind, row, metric):
        ids = [row[kind]] if kind == 'weapon' else row[kind].values() if kind == 'parts' else row[kind]
        total = [F(0), F(0)]
        for uid in ids:
            check()
            if not uid:
                # Keys with empty entries have already been validated by the
                # optimizer; an unknown part/weapon is never an empty slot.
                if kind == 'keys' or uid == '':
                    continue
                return None
            values = props(kind, uid)
            if values is None:
                return None
            if kind == 'keys' and any(values.get(f) != 0 for f in FLAT.values()):
                return None
            fields = (FLAT[metric], FIELDS[metric]) if metric in FLAT else (FIELDS[metric], None)
            for i, field in enumerate(fields):
                if field is None:
                    continue
                value = values.get(field)
                if value is None or value < 0:
                    return None
                total[i] += F(value)
        return tuple(total)

    def compare(pos, metric):
        did = int(engine.members[pos])
        if metric not in panel.results.get(did, {}).get('metrics', {}):
            return dict(before=None, after=None, delta=None, status='missing_panel')
        calc = panel.calculated_combat_metric(did, metric)
        if calc['status'] != 'calculated' or calc['exact'] is None:
            return dict(before=None, after=None, delta=None, status=calc['status'])
        exact = F(calc['exact'])

        def unavailable(status):
            return dict(before=exact, after=None, delta=None, status=status)

        changes = [k for k in ('keys', 'weapon', 'parts') if before[pos][k] != after[pos][k]]
        if not changes:
            return dict(before=exact, after=exact, delta=F(0), status='unchanged')
        detail = panel.metric(did, metric, display_mode='detail')
        terms = {r['key']:r['value'] for r in detail['rows']}
        groups = detail['groups']
        flat = metric in FLAT
        dx, dy = F(0), F(0)
        for kind in changes:
            old, new = (contribution(kind, r[pos], metric) for r in (before, after))
            if old is None or new is None:
                return unavailable('unknown_equipment')
            # Common keys are a subset of the panel key term. Bond keys and
            # other fixed contributions must remain in the reference total.
            if kind == 'keys':
                section, i = ('bonus_pp', 1) if flat else ('direct', 0)
                term = terms.get((section, kind))
                agree = term is not None and term >= old[i]
            elif flat:
                agree = terms.get(('base', kind)) == old[0] and terms.get(('bonus_pp', kind)) == old[1]
            else:
                agree = terms.get(('direct', kind)) == old[0]
            if not agree:
                return unavailable('component_mismatch')
            dx += new[0]-old[0]
            dy += new[1]-old[1]
        if flat:
            a = F(groups['base']['subtotal']) + dx
            b = 1 + (F(groups['bonus_pp']['subtotal']) + dy)/100
            if a < 0 or b < 0:
                return unavailable('component_mismatch')
            projected = a*b + F(groups['emblem']['subtotal'])
        else:
            projected = exact + dx
        return dict(before=exact, after=projected, delta=projected-exact, status='calculated')

    comparison = {}
    for pos in result['order']:
        check()
        comparison[pos] = {metric:compare(pos, metric) for metric in FIELDS}
        if pos in result['scores']:
            goal = comparison[pos][result['goals'][pos]]
            if (goal['before'], goal['after']) != tuple(result['scores'][pos]):
                raise ValueError('최적화 목표와 전체 능력치 비교 불일치')
    for pos, targets in result.get('minimum_goals', {}).items():
        for target in targets:
            if target['actual'] is not None and comparison[pos][target['metric']]['after'] != target['actual']:
                raise ValueError('최소 목표와 전체 능력치 비교 불일치')
    check()
    return {**result, 'panel_comparison':comparison}


def format_panel_comparison(result, names):
    """Copyable report. Percentage stat changes are percentage points."""
    lines = ['전체 능력치 비교 (정적 패널 계산값)']
    for pos, metrics in result['panel_comparison'].items():
        lines.append(names[pos])
        for metric, row in metrics.items():
            unit = '%' if metric not in FLAT else ''
            delta_unit = '%p' if unit else ''
            goal = ' [목표]' if metric == result['goals'][pos] else ''
            before, after, delta = (row[k] for k in ('before','after','delta'))
            def value(v, suffix):
                return display_number(v)+(suffix if v is not None else '')
            change = ('+' if delta is not None and delta > 0 else '') + value(delta, delta_unit)
            status = STATUS_LABELS.get(row['status'], '계산 미확인')
            lines.append(f"  {METRICS[metric]}{goal}: {value(before, unit)} → {value(after, unit)} ({change}) · {status}")
    return '\n'.join(lines)


def minimum_goal_status(target):
    """State text for a verified, bounded or unavailable minimum target."""
    if target['met']:
        return '충족'
    if target['actual'] is None or target.get('reason'):
        return '계산 불가'
    if not target['search_complete']:
        return '미달 · 탐색 제한'
    return '미달 · 우선순위 기준'


def minimum_goal_summary(result):
    targets = [t for rows in result.get('minimum_goals', {}).values() for t in rows]
    required = [t for t in targets if not t['ignore']]
    optional = [t for t in targets if t['ignore']]
    return dict(required_met=sum(t['met'] for t in required), required_total=len(required),
                optional_met=sum(t['met'] for t in optional), optional_total=len(optional),
                unavailable=sum(t['actual'] is None for t in targets),
                incomplete=sum(t['actual'] is not None and not t['met'] and not t['search_complete'] for t in targets))
