"""Opt-in own shield and resource continuity for the observed sequence."""
from decimal import localcontext
from ..combat_formula_research import _number
from .receipts import _shape, _int, _bool
from .buff_receipts import shield_receipts
from .sentinel_makiatto import resource_observations, SHIELD_RECEIPTS
from .makiatto_chain import selected_chain_ids

VITAL_EVENTS = frozenset(('shield_cast', 'shield_change', 'chain_cast', 'resource_change',
                          'own_action_end', 'leap_refund', 'kill_gain', 'pro_gain'))


class Vitals:
    def __init__(self, module, allowed, rank, owner, keys, state):
        _shape(state, ('point_cap', 'initial_points', 'initial_shield', 'shield_effect_observed'))
        self.module, self.allowed, self.rank, self.owner = module, allowed, rank, owner
        self.keys = [k for k in keys if k in (203401, 203403, 921034)]
        self.cap = _int(state['point_cap'], 1, 1000, '지수 상한')
        self.points = _int(state['initial_points'], 0, self.cap, '초기 지수')
        self.shield = self.amount(state['initial_shield'])
        self.effect = _bool(state['shield_effect_observed'])
        self.events = []
        self.pending_cast = None
        self.last_shield = None
        self.action_ids = set()
        self.used_enemy_actions = set()
        self.rows = []

    @staticmethod
    def amount(value):
        number = _number(value, '관측 보호막')
        if not 0 <= number <= 10**12:
            raise ValueError('보호막 범위 오류')
        return number

    def turn_start(self, e):
        if self.pending_cast is not None:
            raise ValueError('시전 후 첫 타격 관측 필요')
        self.events.append(e)

    def point_change(self, e):
        before = _int(e['points_before'], 0, self.cap, '이전 지수')
        after = _int(e['points_after'], 0, self.cap, '이후 지수')
        if before != self.points:
            raise ValueError('직전 지수와 불일치; 별도 변화 관측 필요')
        self.points = after
        return before, after

    def shield_change(self, e):
        before, after = self.amount(e['shield_before']), self.amount(e['shield_after'])
        if before != self.shield or _bool(e['effect_before']) != self.effect:
            raise ValueError('직전 보호막 또는 효과 관측 불일치')
        self.shield, self.effect = after, _bool(e['effect_after'])
        return dict(shield_before=before, shield_after=after, shield_effect_observed=self.effect)

    def compare_gain(self, e, kind, ref, **extras):
        before, after = self.point_change(e)
        self.events.append(dict(event=kind, occurrence=e['occurrence'], cast_occurrence=ref,
                                points_before=before, points_after=after,
                                isolated_gain_observed=e['isolated_gain_observed'], **extras))
        return resource_observations(self.module, self.allowed, self.resource_state(), self.rank)['observations'][-1]

    def resource_state(self):
        return dict(key_ids=self.keys, point_cap=self.cap, events=self.events)

    def first_hit(self, hit):
        if self.pending_cast is None or self.pending_cast['skill_id'] != hit['skill_id']:
            raise ValueError('한파 첫 타격의 동일 스킬 시전 관측 필요')
        ref = self.pending_cast['occurrence']
        self.pending_cast = None
        return ref

    def ambush(self):
        if not self.effect:
            raise ValueError('매복 직전 특정 보호막 효과 활성 관측 필요')
        return dict(shield_amount_observed=self.shield, shield_effect_observed=self.effect,
                    latest_shield_cast_occurrence=self.last_shield, automatic_activation=False)

    def record_pro(self, hit):
        self.events.append(dict(event='pro_hit', occurrence=hit['occurrence'], skill_id=hit['skill_id']))

    def apply(self, e, actions, stack, pending_chain, *, gain_hit=None):
        kind, n = e['event'], e['occurrence']
        common = ('event', 'occurrence', 'unit_id')
        pf = ('points_before', 'points_after')
        sf = ('shield_before', 'shield_after', 'effect_before', 'effect_after')
        if _int(e.get('unit_id'), 1, 1000000, '인형') != self.owner:
            raise ValueError('동일 마키아토 상태 관측 필요')
        if kind in ('shield_cast', 'chain_cast', 'own_action_end', 'leap_refund') and (stack or pending_chain is not None or self.pending_cast is not None):
            raise ValueError('미완료 공격 중 시전/행동 종료/반환 관측 불가')
        result = dict(event=kind, occurrence=n)
        if kind in ('shield_cast', 'chain_cast'):
            _shape(e, common+pf+('skill_id', 'spent_points')+(sf+('initial_attack','max_hp','isolated_grant_observed') if kind=='shield_cast' else ()))
            sid = _int(e['skill_id'], 1, 10**10, '스킬')
            rules = set(SHIELD_RECEIPTS) & self.allowed if kind=='shield_cast' else selected_chain_ids(self.allowed, self.keys)
            if sid not in rules:
                raise ValueError('현재 돌파 및 고유키의 한파 또는 보호막 시전 필요')
            before, after = self.point_change(e)
            spent = _int(e['spent_points'], 0, before, '소비 지수')
            if before-after != spent:
                raise ValueError('분리된 시전 소비 지수 불일치')
            cast = dict(event='cast', occurrence=n, skill_id=sid, spent_points=spent)
            self.events.append(cast)
            result.update(skill_id=sid, points_before=before, points_after=after, spent_points=spent)
            if kind=='chain_cast':
                self.pending_cast = cast
            else:
                proof = shield_receipts(self.module, self.allowed, dict(skill_id=sid, source_id=self.owner,
                    source_basis_value=e['initial_attack'], recipients=[dict(target_id=self.owner,target_max_hp=e['max_hp'])],
                    confirmed_other_allies=0), self.rank)
                changed = self.shield_change(e)
                isolated = _bool(e['isolated_grant_observed'])
                nominal = proof['targets'][0]['base_capped_without_other_modifiers']
                # No replacement/stacking or rounding assumed when a shield already exists.
                with localcontext() as ctx:
                    ctx.prec = 256
                    delta = changed['shield_after']-nominal if isolated and changed['shield_before']==0 else None
                result.update(**changed, shield_formula=proof, observed_minus_nominal=delta)
                self.last_shield = n
        elif kind=='shield_change':
            _shape(e, common+sf+('reason','enemy_action_id','shield_consumed'))
            reason = e['reason']
            if reason not in ('enemy_damage','external_change'):
                raise ValueError('보호막 변화 원인 필요')
            changed = self.shield_change(e)
            if reason=='enemy_damage':
                aid = _int(e['enemy_action_id'], 1, 1000000, '적 행동')
                action = actions.get(aid)
                if (not action or action.get('outcome')!='executed' or action['attack_target_kind']!='other'
                        or action['attack_target_id']!=self.owner or aid in self.used_enemy_actions):
                    raise ValueError('동일 인형에 실행된 미사용 적 행동 필요')
                consumed = self.amount(e['shield_consumed'])
                with localcontext() as ctx:
                    ctx.prec = 256
                    if changed['shield_before']-changed['shield_after'] != consumed:
                        raise ValueError('분리된 보호막 소모량 불일치')
                self.used_enemy_actions.add(aid)
            elif e['enemy_action_id'] is not None or e['shield_consumed'] is not None:
                raise ValueError('외부 변화에 공격 소모량을 추정하지 않음')
            result.update(**changed, reason=reason, enemy_action_id=e['enemy_action_id'],
                          shield_consumed=None if reason=='external_change' else consumed)
        elif kind=='resource_change':
            _shape(e, common+pf+('reason',))
            if e['reason']!='other_observed':
                raise ValueError('별도 관측 지수 변화 필요')
            before, after = self.point_change(e)
            result.update(points_before=before, points_after=after, nominal_gain=None)
        elif kind=='own_action_end':
            _shape(e, common+('action_id','gain'))
            aid = _int(e['action_id'], 1, 10**12, '자신 행동 ID')
            if aid in self.action_ids:
                raise ValueError('자신 행동 종료 중복')
            self.action_ids.add(aid)
            gain = e['gain']
            if gain is not None:
                _shape(gain, pf+('cast_occurrence','isolated_gain_observed'))
                result['gain'] = self.compare_gain(dict(gain, occurrence=n), 'action_end_gain', gain['cast_occurrence'], action_id=aid)
            else:
                result['gain'] = None
            result['action_id'] = aid
        elif kind=='kill_gain':
            _shape(e, common+pf+('cast_occurrence','hit_occurrence','kill_observed','isolated_gain_observed'))
            if (stack or self.pending_cast is not None or gain_hit is None or not gain_hit['key_variant']
                    or not gain_hit['hit_observed'] or gain_hit['observed_hp_lost'] <= 0 or gain_hit['target_hp_after'] != 0
                    or _int(e['hit_occurrence'], 1, n-1, '처치 타격') != gain_hit['occurrence']
                    or _int(e['cast_occurrence'], 1, n-1, '처치 시전') != gain_hit['cast_occurrence']
                    or not _bool(e['kill_observed'])):
                raise ValueError('직전 고유키 한파의 동일 시전 처치 타격 필요')
            result['gain'] = self.compare_gain(e, kind, e['cast_occurrence'], kill_observed=True)
            result['hit_occurrence'] = gain_hit['occurrence']
        elif kind=='pro_gain':
            _shape(e, common+pf+('cast_occurrence','isolated_gain_observed'))
            if (stack or pending_chain is not None or self.pending_cast is not None or gain_hit is None
                    or _int(e['cast_occurrence'], 1, n-1, '치환 공격') != gain_hit['occurrence']):
                raise ValueError('직전 프로의 수단 공격 관측 필요')
            result['gain'] = self.compare_gain(e, kind, e['cast_occurrence'])
        elif kind=='leap_refund':
            _shape(e, common+pf+('cast_occurrence','isolated_gain_observed'))
            result['gain'] = self.compare_gain(e, kind, e['cast_occurrence'])
        self.rows.append(result)
        return result

    def finish(self):
        return dict(observations=self.rows, resource=resource_observations(self.module,self.allowed,self.resource_state(),self.rank),
                    current_points=self.points, current_shield=self.shield, shield_effect_observed=self.effect,
                    pending_cast_occurrence=None if self.pending_cast is None else self.pending_cast['occurrence'],
                    automatic_activation=False, damage_scoring=False)
