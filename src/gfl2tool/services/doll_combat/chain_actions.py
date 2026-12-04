"""Explicit same-turn extra cast observations, not an inferred action economy.

Movement is recorded independently and never grants a cast. The source is
validated by active_buffs before this ledger receives the observation.
"""
from copy import deepcopy
from .receipts import _int
from .profile import _rank_catalog, reviewed_cast_skills
from .registry import BY_DOLL
from .team_resources import DEDICATED

MAX_OBSERVED_ACTIONS = 3


def validate_action_observation(event):
    if event['action_kind'] == 'move_again':
        _int(event['observed_tiles'], 0, 1000, '실측 재이동 칸')
    else:
        _int(event['observed_action_count'], 1, MAX_OBSERVED_ACTIONS, '관측 추가 행동 수')
        ids = event['allowed_skill_ids']
        if not isinstance(ids, list) or not 1 <= len(ids) <= 32:
            raise ValueError('관측 허용 스킬 목록 필요')
        for sid in ids:
            _int(sid, 1, 10**9, '허용 스킬')
        if len(set(ids)) != len(ids):
            raise ValueError('허용 스킬 중복')


def eligible_grants(state, unit, skill, turn):
    return [g['grant_occurrence'] for g in state['chain_extra_action_grants'].values()
            if g['unit_id']==unit and g['turn']==turn and g['remaining']>0 and skill in g['allowed_skill_ids']]


class ChainActions:
    def __init__(self, roster):
        self.roster = roster
        self.grants = {}
        self.observations = []
        self.uses = []

    def observe(self, e, ref, turn, survival):
        u = e['recipient_id']
        if not turn or u not in self.roster or survival.allies.get(u,{}).get('hp')==0:
            raise ValueError('확인된 턴 및 생존 수신 인형 필요')
        row = dict(reference=deepcopy(ref), unit_id=u, turn=turn, action_kind=e['action_kind'],
                   automatic_rule_confirmed=False)
        if e['action_kind']=='move_again':
            row.update(observed_tiles=e['observed_tiles'], path_legality_confirmed=False)
        else:
            member = self.roster[u]
            did, rank = member['doll_id'], member['rank']
            if did in DEDICATED:
                raise ValueError('전용 행동 원장 인형의 일반 추가 행동 미지원')
            legal = {r['skill_id'] for r in _rank_catalog()[0][did,rank]} & reviewed_cast_skills(BY_DOLL[did])
            if not set(e['allowed_skill_ids']) <= legal:
                raise ValueError('현재 돌파의 검토된 허용 스킬 필요')
            n = e['occurrence']
            self.grants[n] = dict(grant_occurrence=n, unit_id=u, turn=turn,
                                  allowed_skill_ids=list(e['allowed_skill_ids']),
                                  observed_action_count=e['observed_action_count'], remaining=e['observed_action_count'])
            row.update(grant=deepcopy(self.grants[n]))
        self.observations.append(deepcopy(row))
        return row

    def validate_cast(self, e, turn, survival):
        n = _int(e['chain_extra_action_grant'],1,e['occurrence']-1,'추가 행동 부여 발생 번호')
        r = e.get('receipt')
        if e['event']!='team_resource_event' or not isinstance(r,dict) or r.get('event')!='confirmed_skill_cast' or 'replacement' in r:
            raise ValueError('일반 추가 행동은 검토된 직접 시전만 지원')
        u = _int(e.get('unit_id'),1,1000000,'추가 행동 인형')
        sid = _int(r.get('skill_id'),1,10**9,'추가 행동 스킬')
        g = self.grants.get(n)
        if not g or g['unit_id']!=u or g['turn']!=turn or g['remaining']<=0 or sid not in g['allowed_skill_ids']:
            raise ValueError('동일 턴의 사용 가능한 관측 추가 행동 필요')
        if survival.allies.get(u,{}).get('hp')==0:
            raise ValueError('사망 인형 추가 행동 불가')
        return g

    def consume(self, e, grant):
        grant['remaining'] -= 1
        row = dict(grant_occurrence=grant['grant_occurrence'], cast_occurrence=e['occurrence'],
                   unit_id=grant['unit_id'], turn=grant['turn'], skill_id=e['receipt']['skill_id'], remaining=grant['remaining'])
        self.uses.append(row.copy())
        return row

    def result(self):
        return dict(chain_action_observations=deepcopy(self.observations),
                    chain_extra_action_grants=deepcopy(self.grants), chain_extra_action_uses=deepcopy(self.uses))
