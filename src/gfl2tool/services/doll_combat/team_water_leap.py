"""Connect isolated leap-one observations to recorded shared-clock attacks."""
from fractions import Fraction

from .mechanics import resolve_doll_mechanics


def leap_links(revision, state, unit, provider, rank, sf_hits, hits, other, raw, turns):
    result = resolve_doll_mechanics(revision=revision,doll_id=1025,rank=rank,
        mechanic='tololo_leap_one_observations',state=state)['result']
    if state['owner_id']!=unit:
        raise ValueError('도약키 관측 소유자 불일치')
    links = []
    inputs = {e['occurrence']:e for e in state['events']}
    for row in result['events']:
        n = row['occurrence']
        if n in raw or n in other:
            raise ValueError('도약키 관측 발생 번호 충돌')
        turn = max((t for k,t in turns.items() if k<n),default=0)
        d = row['detail']
        if row['event']=='active_skill_gain':
            source = hits.get(d['cast_id'])
            if (source is None or source['occurrence']>=n or source['turn']!=turn or
                    source['skill_id']!=d['skill_id'] or other[source['occurrence']]['other_confirmed_gain']!=2):
                raise ValueError('동일 턴 토로로 공격과 별도 확인 지수 2점 연결 필요')
            link = dict(row,trigger_occurrence=source['occurrence'],trigger_identity_verified=True,
                        gain_already_accounted=True,gain_order_confirmed=False)
            source['tololo_leap_gain_candidate'] = link
        else:
            source_rows = [h for (k,_),h in sf_hits.items() if k==d['hit_id'] and h['event'] in
                ('springfield_direct','talis_counter','talis_support','eagle_peck') and h['skill_id']!=10470101 and
                h['exact_applied_damage'] is not None and Fraction(h['exact_applied_damage'])>0]
            if (len(source_rows)!=1 or d['hit_id']>=n or source_rows[0]['turn']!=turn or
                    d['source_unit_id']!=provider):
                raise ValueError('동일 턴 스프링필드 단일 탁류 실피해 원인 필요')
            source = source_rows[0]
            link = dict(row,trigger_occurrence=source['occurrence'],trigger_identity_verified=True,
                        target_id=source['target_id'],cooldown_continuity_confirmed=False)
            link['detail'] = dict(link['detail'],observed_before=inputs[n]['cooldown_before'])
            source['tololo_leap_cooldown_candidate'] = link
        links.append(link)
    return links
