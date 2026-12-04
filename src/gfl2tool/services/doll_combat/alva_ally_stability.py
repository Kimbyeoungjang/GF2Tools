"""Explicit isolated incoming stability observations for the two tracked allies."""
from .receipts import _shape, _int, _bool
from ..combat_formula_research import _number

EVENTS = ('ally_stability_state', 'ally_stability_damage')


class AllyStability:
    def __init__(self, bridge, cycle):
        self.bridge, self.cycle = bridge, cycle
        self.states, self.hits = {}, {}
        self.multi_hits = {}

    def declare(self, raw, primary, kind):
        if kind != 'other' or not isinstance(raw,list) or not 1 <= len(raw) <= 2:
            raise ValueError('추적 아군의 명시적 피격 목록 필요')
        result = {}
        for item in raw:
            _shape(item, ('recipient_id','hit_count'))
            recipient = _int(item['recipient_id'],1,1000000,'피격 대상')
            if recipient in result or recipient not in self.states:
                raise ValueError('중복 또는 미추적 피격 대상')
            result[recipient] = _int(item['hit_count'],1,64,'관측 타격 수')
        if primary not in result or sum(result.values())>64:
            raise ValueError('주 대상 및 타격 수 제한 필요')
        return result

    def apply(self, event, stack, actions):
        common = ('event','occurrence','recipient_id','before','after','cap')
        state = event['event']=='ally_stability_state'
        _shape(event, common if state else common+('enemy_action_id','nominal_damage','isolated_observed',
                                                   'command_buff_id','active_observed','shield_instance_id')+ (('hit_index',) if 'hit_index' in event else ()))
        recipient = _int(event['recipient_id'],1,1000000,'아군 안정 대상')
        provider = self.bridge.identity
        if recipient != self.bridge.owner and (provider is None or recipient != provider[0]):
            raise ValueError('마키아토 또는 앨바 안정 관측 필요')
        cap = _int(event['cap'],1,10**12,'안정 지수 상한')
        old = self.states.get(recipient)
        before = event['before']
        if before is not None:
            before = _int(before,0,cap,'이전 안정 지수')
        after = _int(event['after'],0,cap,'이후 안정 지수')
        if (old is None) != (before is None) or (old is not None and (old['current'] != before or old['cap'] != cap)):
            raise ValueError('아군 안정 지수 전후 연속성 필요')
        role = 'makiatto' if recipient == self.bridge.owner else 'alva'
        result = dict(recipient_id=recipient,recipient_role=role,before=before,after=after,cap=cap,
                      automatic_activation=False,break_rule_confirmed=False)
        if state:
            if stack:
                raise ValueError('적 행동 외부의 안정 초기/변경 관측 필요')
        else:
            aid = _int(event['enemy_action_id'],1,1000000,'적 행동')
            if before is None or not stack or stack[-1]!=aid or not _bool(event['isolated_observed']) or after>before:
                raise ValueError('현재 적 행동의 분리된 안정 피해 관측 필요')
            action = actions[aid]
            plan = action.get('ally_hit_plan')
            if plan is None:
                if ('hit_index' in event or aid in self.hits or action['attack_target_kind']!='other'
                        or action['attack_target_id']!=recipient):
                    raise ValueError('단일 안정 피해 대상/횟수 불일치')
            else:
                count = plan.get(recipient)
                if count is None or 'hit_index' not in event:
                    raise ValueError('선언된 피격 대상 및 타격 번호 필요')
                index = _int(event['hit_index'],1,count,'대상별 타격 번호')
                if index != self.multi_hits.get((aid,recipient),0)+1:
                    raise ValueError('대상별 타격 번호 연속성 필요')
                result.update(hit_index=index,declared_hit_count=count,observed_multi_hit=True)
            raw = _int(event['nominal_damage'],0,10**12,'명목 안정 피해')
            active = _bool(event['active_observed'])
            command, instance = event['command_buff_id'], event['shield_instance_id']
            shield = self.bridge.shield if role=='makiatto' else self.bridge.own_shield
            if active:
                if (206503 not in self.cycle.keys or provider is None or type(command) is not int or command!=106509031
                        or shield is None or _number(shield['amount'],'혹한 보호막')<=0
                        or _int(instance,1,1000000,'혹한 보호막 인스턴스')!=shield['instance_id']):
                    raise ValueError('고유키 및 피해 전 활성 혹한 보호막 관측 필요')
            elif command is not None or instance is not None:
                raise ValueError('비활성 명령/보호막 참조 불가')
            baseline = min(before,raw)
            reduced = min(before,max(0,raw-1)) if active else baseline
            actual = before-after
            result.update(enemy_action_id=aid,provider_rank=None if provider is None else provider[1],
                          key_active_observed=active,command_buff_id=command,shield_instance_id=instance,
                          nominal_damage=raw,observed_decrease=actual,baseline_clamped=baseline,
                          key_clamped=reduced,baseline_signed_error=actual-baseline,key_signed_error=actual-reduced,
                          distinguishable=active and baseline!=reduced,observed_zero_after=after==0,
                          formula_confirmed=False)
            self.hits[aid] = event['occurrence']
            if plan is not None:
                self.multi_hits[aid,recipient] = index
        self.states[recipient] = dict(current=after,cap=cap)
        return result

    def validate_end(self, aid, outcome, action):
        plan = action.get('ally_hit_plan')
        if outcome == 'interrupted':
            if plan is None:
                raise ValueError('부분 중단에는 명시적 다중 타격 계획 필요')
            observed = sum(self.multi_hits.get((aid, r), 0) for r in plan)
            if not 0 < observed < sum(plan.values()):
                raise ValueError('부분 실행 및 미실행 타격이 모두 관측되어야 함')
        elif aid in self.hits and outcome != 'executed':
            raise ValueError('안정 피해 관측 이후 적 행동 취소 불가')
        if outcome == 'executed' and plan is not None:
            if any(self.multi_hits.get((aid, r), 0) != n for r, n in plan.items()):
                raise ValueError('선언된 아군 타격 관측 누락')
        if (outcome == 'executed' and action['attack_target_kind'] == 'other'
                and action['attack_target_id'] in self.states and aid not in self.hits):
            raise ValueError('추적 아군의 실행 완료 공격에 안정 피해 관측 필요 (0 포함)')
        if plan is not None:
            recipients = [dict(recipient_id=r, planned=n, observed=self.multi_hits.get((aid, r), 0),
                               unexecuted=n-self.multi_hits.get((aid, r), 0)) for r, n in sorted(plan.items())]
            return dict(recipients=recipients, planned=sum(r['planned'] for r in recipients),
                        observed=sum(r['observed'] for r in recipients),
                        unexecuted=sum(r['unexecuted'] for r in recipients),
                        interruption_observed=outcome == 'interrupted', automatic_rule_confirmed=False)
        return None

    def finish(self):
        return dict(recipients=self.states,damage_action_ids=sorted(self.hits),automatic_activation=False,
                    break_rule_confirmed=False,observation_complete=False,
                    **(dict(multi_hit_counts=[dict(action_id=a,recipient_id=r,count=n) for (a,r),n in sorted(self.multi_hits.items())]) if self.multi_hits else {}))
