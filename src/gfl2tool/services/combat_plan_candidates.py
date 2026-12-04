"""Compare complete candidate plans under identical explicit baseline conditions.

This is a research selector over caller-supplied candidates, not a generator,
UID/ownership validator, or authority to apply any candidate. No probabilities
or weights are inferred across scenarios or dolls.
"""
from .combat_plan_review import compare_plan_review, remolding_for_side, phenomenon_for_side
from .combat_scenarios import _panel

SCHEMA = 'gf2-combat-plan-candidates-1'
MAX_CANDIDATES = 8
_REVIEW_KEYS = {'schema','revision','stacking_model','members','scenarios'}


def _baseline_signature(review):
    members = review['members']
    return {
        'members': {pos: (_panel(row['before']), row['equipment']['before'], tuple(sorted(remolding_for_side(row, 'before'))) if remolding_for_side(row, 'before') is not None else None, tuple(sorted(phenomenon_for_side(row,'before'))) if phenomenon_for_side(row,'before') is not None else None, tuple(sorted(row['key_ids']['before'])) if 'key_ids' in row else None) for pos,row in members.items()},
        'scenarios': {scenario['name']: {pos: [{key:value for key,value in hit.items() if key not in ('after','after_state','after_phenomenon_state','after_key_confirmations','after_skill_coefficient_id')}
                       for hit in hits] for pos,hits in scenario['members'].items()} for scenario in review['scenarios']},
    }


def compare_plan_candidates(*, schema, candidates):
    """Pareto screen: require every member/scenario to be non-decreasing.

    Baseline and common hit conditions must be identical. Candidate-specific
    after-state and manual effects are explicit caller assertions. Scenarios
    and positions are aligned by name/key, not by input order. Keep whole
    plans indivisible, even when one position is best in another candidate.
    If alternatives trade off distinct conditions, report all non-dominated
    alternatives rather than inventing a weighting or probability.
    """
    if schema!=SCHEMA or not isinstance(candidates,list) or not 2<=len(candidates)<=MAX_CANDIDATES:
        raise ValueError('후보 비교는 2~8개 계획이 필요합니다.')
    names, rows, vectors = set(), [], {}
    baseline, reference = None, None
    for item in candidates:
        if not isinstance(item,dict) or set(item)!={'name','review'}:
            raise ValueError('후보 비교 입력 형식 오류')
        name, review = item['name'], item['review']
        if not isinstance(name,str) or not name.strip() or len(name)>100 or name in names:
            raise ValueError('후보 이름 오류 또는 중복')
        names.add(name)
        if not isinstance(review,dict) or set(review)!=_REVIEW_KEYS:
            raise ValueError(f'{name}: 제대 비교 형식 오류')
        try:
            result = compare_plan_review(**review)
        except (ValueError,TypeError,KeyError) as exc:
            raise ValueError(f'{name}: {exc}') from exc
        signature = _baseline_signature(review)
        if baseline is None:
            baseline = signature
        elif signature!=baseline:
            raise ValueError(f'{name}: 기존 능력치·장비 또는 공통 전투 조건 불일치')
        old = {(s['name'],pos):row['expected_total']['before'] for s in result['scenarios'] for pos,row in s['members'].items()}
        if reference is None:
            reference = old
        elif old!=reference:
            raise ValueError(f'{name}: 기존 계산 결과 불일치')
        vectors[name] = {(s['name'],pos):row['expected_total']['after'] for s in result['scenarios'] for pos,row in s['members'].items()}
        rows.append({'name':name,'review':result,'eligible':result['all_members_non_decreasing'],
                     'improves':result['any_improvement']})
    safe = [row['name'] for row in rows if row['eligible'] and row['improves']]
    dominated = {}
    for name in safe:
        values = vectors[name]
        winners = [other for other in safe if other!=name and all(vectors[other][key]>=value for key,value in values.items())
                   and any(vectors[other][key]>value for key,value in values.items())]
        if winners:
            dominated[name] = winners
    frontier = [name for name in safe if name not in dominated]
    return {'schema':SCHEMA,'model_status':'community_research_only','candidates':rows,
            'eligible_improving_candidates':safe,'dominated_by':dominated,'pareto_front':frontier,
            'unique_research_choice':frontier[0] if len(frontier)==1 else None,
            'retain_current_if_no_improvement':not frontier,
            'scope':'caller-supplied whole-plan comparison only; same baseline and common hit inputs; no inferred weights, probabilities, ownership validation, automatic gear search, plan saving, or actual combat validation'}
