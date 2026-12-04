"""Opt-in Alva gauge and dedicated stack observations, not an auto rotation."""
from .receipts import _shape, _int, _bool

EVENTS = ('alva_cycle_init', 'alva_cycle_gain', 'alva_stability_key_observation', 'alva_attack_key_gain', 'alva_attack_key_state')
GAINS = {'action_end': (106508011, 3, 1), 'counter_end': (106508012, 1, 0),
         'battle_start_key': (10650902, 3, 3)}


class AlvaCycle:
    def __init__(self, ultimate):
        self.ultimate = ultimate
        self.stacks = None
        self.cap = None
        self.keys = set()
        self.used = set()
        self.init_occurrence = None
        self.gains = []
        self.attack_stacks = None
        self.attack_grants = set()

    def apply(self, e, turn, stack, rows, thorn):
        u = self.ultimate
        common = ('event', 'occurrence', 'provider_id', 'provider_rank')
        if e['event'] == 'alva_stability_key_observation':
            return self.stability(e, rows, thorn)
        if e['event'] == 'alva_attack_key_state':
            return self.attack_state(e, stack, rows)
        if e['event'] == 'alva_attack_key_gain':
            return self.attack_gain(e, rows)
        is_init = e['event'] == 'alva_cycle_init'
        _shape(e, common+ (('stack_cap', 'stacks', 'key_ids') if is_init else
            ('reason','source_id','source_buff_id','points_before','points_after','stacks_before','stacks_after','isolated_observed')))
        u.bridge.bind(e['provider_id'], e['provider_rank'])
        if u.points is None:
            raise ValueError('앨바 초기 지수 관측 필요')
        if is_init:
            if self.stacks is not None or stack or u.casts or u.echo_casts or u.bridge.counters or any(r['event']=='alva_direct_attack' for r in rows):
                raise ValueError('앨바 첫 행동 이전 전용 스택 초기 관측 필요')
            cap = _int(e['stack_cap'], 1, 999, '관측 전용 스택 상한')
            keys = e['key_ids']
            if (not isinstance(keys, list) or any(type(k) is not int for k in keys)
                    or len(set(keys)) != len(keys) or not set(keys) <= set(range(206501,206507)) | {921065}):
                raise ValueError('앨바 장착 키 관측 필요')
            self.stacks = _int(e['stacks'], 0, cap, '전용 스택')
            self.cap, self.keys = cap, set(keys)
            self.init_occurrence = e['occurrence']
            return dict(stacks=self.stacks, stack_cap=cap, key_ids=sorted(self.keys), stack_cap_runtime_confirmed=False)
        reason = e['reason']
        if self.stacks is None or not isinstance(reason,str) or reason not in GAINS or not _bool(e['isolated_observed']):
            raise ValueError('분리된 앨바 지수·스택 획득 관측 필요')
        buff, gain, stack_gain = GAINS[reason]
        if _int(e['source_buff_id'],1,10**10,'획득 명령') != buff:
            raise ValueError('획득 원본 명령 불일치')
        ref = _int(e['source_id'],1,1000000,'획득 원인 ID')
        if reason == 'battle_start_key':
            if (206502 not in self.keys or turn != 1 or ref != self.init_occurrence or stack
                    or not rows or rows[-1]['occurrence'] != ref):
                raise ValueError('전투 시작 키의 초기 관측 직후 1회 필요')
        elif reason == 'counter_end':
            source = next((r for r in u.bridge.counters if r['occurrence']==ref),None)
            if not source or source['turn'] != turn or not stack or source['enemy_action_id'] != stack[-1]:
                raise ValueError('현재 적 행동의 앨바 반격 관측 필요')
            prior = next((r for r in reversed(rows) if r['event'] not in ('alva_shield_conversion','alva_thorn_absorb')), None)
            if not prior or not ((prior['event']=='alva_counter' and prior['occurrence']==ref)
                    or (prior['event']=='alva_counter_damage' and prior['counter_occurrence']==ref)):
                raise ValueError('동일 반격 직후 분리된 지수 획득 관측 필요')
        elif stack:
            raise ValueError('적 행동 중 앨바 자체 행동 종료 미지원')
        token = (reason,ref)
        if token in self.used:
            raise ValueError('동일 원인 지수 획득 중복')
        before = _int(e['points_before'],0,u.cap,'이전 지수')
        after = _int(e['points_after'],before,u.cap,'이후 지수')
        sb = _int(e['stacks_before'],0,self.cap,'이전 스택')
        sa = _int(e['stacks_after'],sb,self.cap,'이후 스택')
        if before != u.points or sb != self.stacks or (not stack_gain and sb != sa):
            raise ValueError('앨바 지수/스택 연속성 불일치')
        nominal_points, nominal_stacks = min(u.cap,before+gain), min(self.cap,sb+stack_gain)
        self.used.add(token)
        self.stacks, u.points = sa, after
        self.gains.append(e['occurrence'])
        return dict(reason=reason, source_id=ref, source_buff_id=buff, points_before=before, points_after=after,
                    stacks_before=sb, stacks_after=sa, nominal_gain=gain, nominal_stack_gain=stack_gain,
                    nominal_points_after=nominal_points, nominal_stacks_after=nominal_stacks,
                    observed_points_minus_nominal=after-nominal_points, observed_stacks_minus_nominal=sa-nominal_stacks,
                    automatic_activation=False, source_action_independently_verified=reason=='counter_end')

    def stability(self, e, rows, thorn):
        _shape(e, ('event','occurrence','provider_id','provider_rank','hit_occurrence','target_id',
                   'summon_instance_id','distance','command_buff_id','active_observed'))
        self.ultimate.bridge.bind(e['provider_id'],e['provider_rank'])
        ref = _int(e['hit_occurrence'],1,e['occurrence']-1,'공격 관측')
        target = _int(e['target_id'],1,1000000,'적 대상')
        instance = _int(e['summon_instance_id'],1,10**9,'가시 인스턴스')
        distance = _int(e['distance'],0,4,'가시 기준 거리')
        # An absorb record may immediately follow a hit; it is not another hit.
        last = next((r for r in reversed(rows) if r['event']!='alva_thorn_absorb'),None)
        if (206506 not in self.keys or instance != thorn.active or instance not in thorn.summons
                or _int(e['command_buff_id'],1,10**10,'안정 피해 명령')!=106509062
                or not _bool(e['active_observed']) or not last or last['occurrence']!=ref
                or last['event']=='target_state'):
            raise ValueError('고유키 및 직전 동일 대상의 가시 안정 효과 관측 필요')
        receipt = last.get('target_receipt')
        if (not receipt or receipt['target_id']!=target or receipt.get('nominal_stability_damage') is None
                or last.get('hit_observed') is False or last.get('chain_hit',{}).get('hit_observed') is False):
            raise ValueError('명목 안정 피해가 확인된 실제 타격 필요')
        before, after = receipt['before']['stability'], receipt['after']['stability']
        nominal = receipt['nominal_stability_damage']
        base, with_key = min(before,nominal), min(before,nominal+2)
        observed = before-after
        return dict(hit_occurrence=ref,target_id=target,summon_instance_id=instance,distance=distance,
                    key_id=206506,command_buff_id=106509062,nominal_extra_stability_damage=2,
                    nominal_without_key=nominal,observed_decrease=observed,
                    baseline_clamped=base,with_key_clamped=with_key,
                    baseline_error=observed-base,with_key_error=observed-with_key,
                    distinguishable=base!=with_key, comparable=before>0 and observed>=0,
                    automatic_activation=False,stability_formula_confirmed=False)

    def echo(self, result):
        if self.stacks is None:
            return
        transition = result['stack_transition']
        self.stacks = transition['after']
        if transition['before']-transition['after']==3 and 206504 in self.keys:
            result['key_attack_stack_candidate'] = dict(key_id=206504, buff_id=106509041, nominal_grant=3,
                nominal_stack_cap=6, attack_bonus_per_stack_permille=30, automatic_activation=False)

    def attack_state(self, e, stack, rows):
        _shape(e, ('event','occurrence','provider_id','provider_rank','buff_id','before','after','isolated_observed'))
        self.ultimate.bridge.bind(e['provider_id'],e['provider_rank'])
        if (206504 not in self.keys or stack or not _bool(e['isolated_observed'])
                or _int(e['buff_id'],1,10**10,'공격력 버프')!=106509041):
            raise ValueError('행동 외부의 고유키 공격력 상태 관측 필요')
        before = e['before']
        after = _int(e['after'],0,6,'이후 공격력 스택')
        if before is None:
            if self.attack_stacks is not None or any(r['event'] in ('alva_echo','alva_ultimate','alva_ultimate_multi','alva_direct_attack','alva_counter') for r in rows):
                raise ValueError('첫 공격 전 초기 공격력 스택 관측 필요')
        elif _int(before,0,6,'이전 공격력 스택')!=self.attack_stacks or after>before:
            raise ValueError('공격력 스택 연속성 및 외부 감소 관측 필요')
        self.attack_stacks = after
        return dict(buff_id=106509041,before=before,after=after,nominal_attack_bonus_permille=after*30,
                    automatic_activation=False,external_change_observed=before is not None)

    def attack_gain(self, e, rows):
        _shape(e, ('event','occurrence','provider_id','provider_rank','cast_occurrence',
                   'buff_id','before','after','isolated_observed'))
        self.ultimate.bridge.bind(e['provider_id'], e['provider_rank'])
        ref = _int(e['cast_occurrence'],1,e['occurrence']-1,'시전 번호')
        prior = next((r for r in reversed(rows) if r['event'] not in ('alva_thorn_absorb','alva_echo_callback')),None)
        if (206504 not in self.keys or ref in self.attack_grants or not prior or prior['occurrence']!=ref
                or prior['event']!='alva_echo' or 'key_attack_stack_candidate' not in prior['echo']
                or _int(e['buff_id'],1,10**10,'공격력 버프')!=106509041 or not _bool(e['isolated_observed'])):
            raise ValueError('직전 스택 소비 시전의 분리된 공격력 버프 관측 필요')
        before = _int(e['before'],0,6,'이전 공격력 스택')
        after = _int(e['after'],before,6,'이후 공격력 스택')
        if before != (self.attack_stacks if self.attack_stacks is not None else 0):
            raise ValueError('공격력 스택 연속성 불일치')
        self.attack_grants.add(ref)
        self.attack_stacks = after
        return dict(cast_occurrence=ref,buff_id=106509041,before=before,after=after,
                    nominal_after=min(6,before+3),observed_minus_nominal=after-min(6,before+3),
                    nominal_attack_bonus_permille=after*30,automatic_activation=False)

    def finish(self):
        return dict(current_stacks=self.stacks, stack_cap=self.cap, key_ids=sorted(self.keys),
                    gain_occurrences=self.gains, automatic_activation=False, observation_complete=False,
                    **(dict(attack_stacks=self.attack_stacks, attack_grant_occurrences=sorted(self.attack_grants)) if self.attack_stacks is not None else {}))
