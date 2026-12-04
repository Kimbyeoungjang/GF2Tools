"""Join explicit second-leap summon observations with the existing water clock."""
from fractions import Fraction

from .mechanics import resolve_doll_mechanics
from .receipts import _shape
from .team_observed_springfield import _receipt_index, _hit


def starlight_links(revision, state, unit, rank, hits, raw, other, turns, sf_context, occupied):
    _shape(state, ('state','damage_receipts'))
    result = resolve_doll_mechanics(revision=revision,doll_id=1025,rank=rank,
        mechanic='tololo_starlight_observations',state=state['state'])['result']
    indexed = _receipt_index(state['damage_receipts'])
    rows = {e['occurrence']:e for e in state['state']['events']}
    out, used, ended, snapshots = [], set(), set(), {}
    for row in result['events']:
        n, kind = row['occurrence'], row['event']
        e = rows[n]
        turn = max((t for k,t in turns.items() if k<=n),default=0)
        if kind=='turn_start':
            if n not in turns or turns[n]!=row['turn']:
                raise ValueError('별빛 공통 턴 시작 불일치')
        elif n in raw or n in other or n in occupied or row['turn']!=turn:
            raise ValueError('별빛 발생 번호 충돌 또는 턴 불일치')
        if kind in ('active_hit','action_end'):
            source_id = e['hit_id'] if kind=='active_hit' else e['action_id']
            source = hits.get(source_id)
            if source is None or source_id>=n or source['turn']!=turn or (kind,source_id) in used:
                raise ValueError('동일 턴 토로로 공격/행동 원인 필요')
            if any(source_id<k<n and v['event']=='tololo_action_start' for k,v in other.items()):
                raise ValueError('후속 행동 시작 전 별빛 원인 관측 필요')
            if kind=='active_hit' and (source['skill_id']!=e['skill_id'] or source['target_id']!=e['target_id'] or source['exact_applied_damage'] is None or Fraction(source['exact_applied_damage'])<=0):
                raise ValueError('인력 표식의 실제 공격 불일치')
            used.add((kind,source_id))
        if kind=='full_turn_end' and any(k>n and max((t for x,t in turns.items() if x<=k),default=0)==turn for k in set(raw)|set(other)):
            raise ValueError('전체턴 종료 후 동일 턴 관측 미지원')
        if kind=='star_call':
            if any(k>n and v['event'] in ('action_start','direct_skill','action_end') and max((t for x,t in turns.items() if x<=k),default=0)==turn for k,v in raw.items()):
                raise ValueError('별빛 공격 후 스프링필드 일반 행동 미지원')
            if any(k>n and h['turn']==turn for k,h in hits.items()):
                raise ValueError('아군 진영 턴 종료 후 토로로 공격 미지원')
            d = row['detail']
            target = d['target_id']
            if str(target) in sf_context[0]['springfield_effects']['allies']:
                raise ValueError('별빛 적 대상 필요')
            receipt = indexed.pop((n,target),None)
            if receipt is None or receipt[0]+receipt[1]<=0:
                raise ValueError('별빛 실피해 영수증 필요')
            hit = _hit(unit,turn,n,0,target,'tololo_star_call',d['skill_id'],
                dict(exact_nominal_damage_basis=d['exact_displayed_basis'],exact_damage_basis_error=d['exact_displayed_error'],nominal_stability_damage=1),receipt)
            hit['kind'] = 'tololo_summon_observed_hit'
            hit['tololo_starlight_candidate'] = {k:v for k,v in d.items() if k!='instance_id'}
            out.append(hit)
            ended.add(turn)
        if kind in ('action_end','active_hit') and turn in ended:
            raise ValueError('별빛 공격 이후 동일 턴 신규 행동 미지원')
        snapshots[n] = {k:row[k] for k in ('energy','orbit','mark_target_id','active_instances')}
        if 'refraction_by_target' in row:
            snapshots[n]['refraction_by_target'] = {str(k):v for k,v in row['refraction_by_target'].items()}
    if indexed:
        raise ValueError('별빛 공격과 연결되지 않은 피해 관측')
    return out, snapshots, result
