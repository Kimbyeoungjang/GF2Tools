"""Explicit target choices, separate from the game's unverified AI mapping."""
from fractions import Fraction

from .receipts import _shape, _int
from ..combat_formula_research import _number

HP_CRITERIA = frozenset(('lowest_hp','highest_hp','lowest_hp_ratio','highest_hp_ratio'))
DISTANCE_CRITERIA = frozenset(('nearest','farthest'))
MATCH_CRITERIA = frozenset(('element_match','weakness_match','has_buff','no_buff','has_debuff','no_debuff'))


def validate_target_group(group, actions, unit):
    """Bind every proposed target to one direct-hit template of the same skill."""
    _shape(group, ('criterion','complete','targets'))
    criterion = group['criterion']
    if not isinstance(criterion,str) or criterion not in HP_CRITERIA | DISTANCE_CRITERIA | MATCH_CRITERIA | {'default'}:
        raise ValueError('확인된 대상 우선순위 종류 필요')
    if group['complete'] is not None and type(group['complete']) is not bool:
        raise ValueError('대상 목록 완전성 true/false/null 필요')
    rows = group['targets']
    if not isinstance(rows,list) or not 1 <= len(rows) <= 24:
        raise ValueError('대상 후보 1~24개 필요')
    ids, targets, signature = [], set(), None
    for row in rows:
        _shape(row, ('action_id','target_id','eligible','value'))
        aid = row['action_id']
        target = _int(row['target_id'],1,1000000,'정책 대상')
        if not isinstance(aid,str) or aid not in actions or aid in ids or target in targets:
            raise ValueError('고유 행동 및 대상 필요')
        action = actions[aid]
        candidate = action.get('candidate')
        if action['unit_id'] != unit or candidate is None:
            raise ValueError('동일 인형의 일반 직접 타격 후보 필요')
        hits = [e['hit'] for e in action['events'] if e['event']=='confirmed_hit']
        # Restrict to one primary hit; do not guess the main target of a chain/AOE.
        if len(hits)!=1 or hits[0]['target_id']!=target or any(
                e['event'] in ('makiatto_first_hit','makiatto_second_hit','vector_fixed_splash','daiyan_attack','klukai_recast_hit_if_available')
                for e in action['events']):
            raise ValueError('대상과 단일 직접 타격 참조 불일치')
        key = (candidate['skill_id'],candidate.get('replacement'))
        if signature is not None and signature != key:
            raise ValueError('대상 그룹은 동일 실제 시전 스킬 필요')
        signature = key
        if row['eligible'] is not None and type(row['eligible']) is not bool:
            raise ValueError('대상 가능 여부 true/false/null 필요')
        value = row['value']
        if criterion in HP_CRITERIA or criterion=='default':
            if value is not None:
                raise ValueError('체력은 원장 참조, 기본값은 명시 값 없음')
        elif criterion in DISTANCE_CRITERIA and value is not None:
            if _number(value,'확인 거리') < 0:
                raise ValueError('음수 거리 금지')
        elif criterion in MATCH_CRITERIA and value is not None and type(value) is not bool:
            raise ValueError('대상 조건 true/false/null 필요')
        ids.append(aid)
        targets.add(target)
    return ids


def choose_target(group, state):
    """Rank confirmed candidates; never invent completeness, ties or stale HP."""
    criterion = group['criterion']
    scores, evidence = {}, []
    uncertain = False
    states = state['enemy_survival_states']
    freshness = state['enemy_state_freshness']
    for row in group['targets']:
        aid, target = row['action_id'],row['target_id']
        item = dict(action_id=aid,target_id=target,eligible=row['eligible'],value=None)
        evidence.append(item)
        if row['eligible'] is False:
            continue
        if row['eligible'] is None:
            uncertain = True
            continue
        enemy = states.get(target)
        if enemy is not None and enemy['hp']==0:
            return dict(status='unresolved',reason='target_already_defeated',evidence=evidence)
        value = row['value']
        if criterion in HP_CRITERIA:
            if enemy is None or not freshness[target]['fresh']:
                uncertain = True
                continue
            item['hp'] = enemy['hp']
            item['max_hp'] = enemy['max_hp']
            score = Fraction(enemy['hp'])
            if criterion.endswith('_ratio'):
                score /= Fraction(enemy['max_hp'])
            if criterion.startswith('lowest'):
                score = -score
            # Keep JSON output numeric/source values, not Fraction objects.
        elif criterion in DISTANCE_CRITERIA:
            if value is None:
                uncertain = True
                continue
            value = _number(value,'확인 거리')
            score = Fraction(value)
            if criterion=='nearest':
                score = -score
        elif criterion in MATCH_CRITERIA:
            if value is None:
                uncertain = True
                continue
            # value is the caller-confirmed membership in the named condition.
            score = int(value)
        else:
            score = 0
        item['value']=value
        scores[aid]=score
    if group['complete'] is not True or uncertain:
        return dict(status='unresolved',reason='target_evidence_incomplete',evidence=evidence)
    if not scores:
        return dict(status='blocked',reason='no_eligible_target',evidence=evidence)
    best = max(scores.values())
    winners = [aid for aid,score in scores.items() if score==best]
    if len(winners)!=1:
        return dict(status='unresolved',reason='target_tie',tied_action_ids=winners,evidence=evidence)
    return dict(status='selected',action_id=winners[0],evidence=evidence)
