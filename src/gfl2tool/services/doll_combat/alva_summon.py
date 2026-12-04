"""Observed liquid-nitrogen thorn lifecycle and enemy shield conversion.
No automatic trigger, allocation, distance formula or damage modifier inference.
"""
from fractions import Fraction
from .receipts import _shape, _int, _bool
from .makiatto_alva import damage_observation
from .support_alva import ICE_VULNERABILITY_COMMANDS
from ..combat_formula_research import _number

EVENTS = ('alva_thorn_remove', 'alva_thorn_convert', 'alva_thorn_absorb', 'alva_thorn_break_attack', 'alva_echo_callback')


class ThornLedger:
    def __init__(self, bridge):
        self.bridge = bridge
        self.active = None
        self.summons = {}
        self.shields = {}
        self.used = set()
        self.allocations = set()
        self.pending = set()
        self.callbacks = set()

    def spawn(self, result, turn):
        instance = result['summon_instance_id']
        if self.active is not None:
            raise ValueError('기존 액화질소 가시 제거 관측 필요')
        if instance in self.summons:
            raise ValueError('소환 인스턴스 재사용 불가')
        self.active = instance
        self.summons[instance] = dict(summon_id=result['summon_id'], tile_id=result['tile_id'], spawn_turn=turn,
                                      nominal_duration=3, removed_turn=None)

    def vulnerability(self, source, proof, targets):
        """Optional same-hit provenance; no inferred aura lifetime or rank binding."""
        _shape(source, ('summon_instance_id', 'target_id', 'distance', 'command_buff_id', 'active_observed'))
        instance = _int(source['summon_instance_id'], 1, 10**9, '가시 인스턴스')
        target = _int(source['target_id'], 1, 1000000, '적')
        command = _int(source['command_buff_id'], 1, 10**10, '빙결 취약 명령')
        distance = _int(source['distance'], 0, 4, '가시 기준 거리')
        if (instance != self.active or instance not in self.summons or target != proof['target_id']
                or target not in targets.states or not _bool(source['active_observed'])
                or command not in ICE_VULNERABILITY_COMMANDS or command != proof['vulnerability_command_buff_id']):
            raise ValueError('활성 가시와 동일 대상의 빙결 취약 관측 필요')
        targets.alive(target)
        return dict(summon_instance_id=instance, target_id=target, distance=distance, command_buff_id=command,
                    nominal_damage_bonus_permille=ICE_VULNERABILITY_COMMANDS[command],
                    rank_binding_confirmed=False, automatic_activation=False)

    def before_event(self, kind):
        if self.pending and kind != 'alva_thorn_absorb':
            raise ValueError('직전 타격의 특수 보호막 흡수 관측 필요')

    def after_event(self, row):
        receipts = [row.get('target_receipt')]
        for key in ('echo','ultimate_multi'):
            receipts.extend(h.get('target_receipt') for h in row.get(key,{}).get('hits',[]))
        for receipt in receipts:
            if receipt and receipt.get('shield_consumed',0) and any(s['remaining'] and s['target_id']==receipt['target_id'] for s in self.shields.values()):
                self.pending.add((row['occurrence'],receipt['target_id']))
        if row['event']=='target_state':
            receipt = row['target_receipt']
            if any(s['remaining'] and s['target_id']==receipt['target_id'] for s in self.shields.values()) and receipt['before']['shield']!=receipt['after']['shield']:
                raise ValueError('특수 보호막 추적 중 외부 보호막 변화 미지원')

    def apply(self, event, turn, targets, rows):
        common = ('event', 'occurrence', 'summon_instance_id')
        kind = event['event']
        instance = _int(event['summon_instance_id'], 1, 10**9, '가시 인스턴스')
        if kind == 'alva_echo_callback':
            _shape(event, common+('cast_occurrence','buff_id','nominal_duration','observed_active'))
            ref = _int(event['cast_occurrence'],1,event['occurrence']-1,'시전 번호')
            cast = next((r for r in rows if r['occurrence']==ref and r['event']=='alva_echo'),None)
            rank = self.bridge.identity[1] if self.bridge.identity else 0
            if (not cast or instance!=self.active or cast['echo']['summon_instance_id']!=instance or cast['turn']!=turn
                    or rank<1 or cast['echo']['stack_transition']['before']-cast['echo']['stack_transition']['after']!=3 or ref in self.callbacks):
                raise ValueError('동일 턴 1돌 이상 3스택 소비 시전의 단일 후속 버프 필요')
            buff = _int(event['buff_id'],1,10**10,'후속 버프')
            if buff not in (10650501,10650502 if rank>=4 else 10650501) or _int(event['nominal_duration'],1,99,'지속')!=3 or not _bool(event['observed_active']):
                raise ValueError('3턴 후속 버프 관측 필요')
            self.callbacks.add(ref)
            return dict(cast_occurrence=ref, observed_buff_id=buff, raw_callback_buff_id=10650501,
                        rank_active_buff_id=10650502 if rank>=4 else 10650501, nominal_duration=3, runtime_binding_confirmed=False)
        if kind == 'alva_thorn_remove':
            _shape(event, common+('reason',))
            if instance != self.active or event['reason'] not in ('expired', 'replaced', 'removed'):
                raise ValueError('활성 가시 제거 관측 필요')
            self.summons[instance].update(removed_turn=turn, reason=event['reason'])
            self.active = None
            return dict(summon_instance_id=instance, reason=event['reason'])
        if kind == 'alva_thorn_convert':
            _shape(event, common+('target_id','distance','provider_attack','shield_instance_id','converted_hp',
                                  'special_shield_absent_observed','before_attack_observed'))
            if instance != self.active or not _bool(event['special_shield_absent_observed']) or not _bool(event['before_attack_observed']):
                raise ValueError('활성 가시 및 공격 전 특수 보호막 부재 관측 필요')
            target = _int(event['target_id'], 1, 1000000, '적')
            _int(event['distance'], 0, 4, '가시 기준 거리')
            if target in (self.bridge.owner, self.bridge.identity[0]) or target not in targets.states:
                raise ValueError('추적 적 필요')
            targets.alive(target)
            old = targets.states[target]
            iid = _int(event['shield_instance_id'], 1, 10**9, '특수 보호막 ID')
            if iid in self.shields or (turn,target) in self.used or any(s['target_id']==target and s['remaining'] for s in self.shields.values()):
                raise ValueError('보호막 중복 또는 턴당 대상별 1회 초과')
            atk = Fraction(_number(event['provider_attack'], '앨바 공격력'))
            if not 0 < atk <= 10**12:
                raise ValueError('양수 공격력 필요')
            amount = _int(event['converted_hp'], 0, old['hp']-1, '체력 변환량')
            expected = min(atk*5, old['hp']-1)
            new = dict(old, hp=old['hp']-amount, shield=old['shield']+amount)
            if new['shield'] > 10**12:
                raise ValueError('보호막 추적 범위 초과')
            targets.states[target] = new
            self.used.add((turn,target))
            self.shields[iid] = dict(target_id=target, summon_instance_id=instance, remaining=amount, absorbed=0,
                                     broken=False, followup_used=False)
            return dict(target_id=target, shield_instance_id=iid, before=old, after=new,
                        exact_nominal_conversion=str(expected), exact_observed_minus_nominal=str(amount-expected),
                        converted_hp=amount, counts_as_damage=False)
        if kind == 'alva_thorn_absorb':
            _shape(event, common+('shield_instance_id','hit_occurrence','target_id','absorbed'))
            iid = _int(event['shield_instance_id'], 1, 10**9, '특수 보호막 ID')
            shield = self.shields.get(iid)
            if not shield or shield['summon_instance_id']!=instance or shield['remaining']<=0:
                raise ValueError('활성 특수 보호막 필요')
            ref = _int(event['hit_occurrence'], 1, event['occurrence']-1, '피해 관측 번호')
            target = _int(event['target_id'], 1, 1000000, '적')
            # Only the immediately preceding hit (or allocations of that same hit) may be linked.
            previous = next((r for r in reversed(rows) if r['event']!='alva_thorn_absorb'), None)
            if (not previous or previous['occurrence']!=ref or shield['target_id']!=target
                    or (ref,target) in self.allocations or (ref,target) not in self.pending):
                raise ValueError('직전 동일 대상 피해의 단일 흡수 관측 필요')
            receipts = [previous.get('target_receipt')]
            for key in ('echo','ultimate_multi'):
                receipts.extend(h.get('target_receipt') for h in previous.get(key,{}).get('hits',[]))
            receipt = next((r for r in receipts if r and r['target_id']==target), None)
            if receipt is None:
                raise ValueError('실제 보호막 손실 원장 필요')
            amount = _int(event['absorbed'], 0, min(receipt['shield_consumed'],shield['remaining']), '특수 보호막 흡수량')
            if shield['remaining']-amount > receipt['after']['shield'] or shield['remaining'] > receipt['before']['shield']:
                raise ValueError('특수 보호막과 전체 보호막 잔량 불일치')
            if receipt['shield_consumed']-amount > receipt['before']['shield']-shield['remaining']:
                raise ValueError('일반 보호막 손실 초과')
            shield['remaining'] -= amount
            shield['absorbed'] += amount
            shield['broken'] = shield['remaining']==0
            if shield['broken']:
                shield['break_turn'] = turn
                shield['break_hit_occurrence'] = ref
            self.allocations.add((ref,target))
            self.pending.discard((ref,target))
            return dict(shield_instance_id=iid, hit_occurrence=ref, **shield)
        _shape(event, common+('shield_instance_id','target_id','summon_distance','provider_distance',
                              'provider_hp','raw_count_operand','damage'))
        iid = _int(event['shield_instance_id'], 1, 10**9, '특수 보호막 ID')
        shield = self.shields.get(iid)
        target = _int(event['target_id'], 1, 1000000, '적')
        if (instance!=self.active or not shield or shield['summon_instance_id']!=instance or shield['target_id']!=target
                or not shield['broken'] or shield['followup_used'] or shield['absorbed']<=0 or shield.get('break_turn')!=turn):
            raise ValueError('활성 가시의 미사용 보호막 파괴 관측 필요')
        prior = next((r for r in reversed(rows) if r['event'] not in ('alva_thorn_absorb','alva_thorn_break_attack')), None)
        if not prior or prior['occurrence']!=shield['break_hit_occurrence']:
            raise ValueError('직전 보호막 파괴에 연결된 추가 공격 필요')
        _int(event['summon_distance'],0,4,'가시 기준 거리')
        _int(event['provider_distance'],0,8,'앨바 기준 거리')
        _int(event['provider_hp'],1,10**12,'앨바 체력')
        rank = self.bridge.identity[1]
        rate = 60 if rank>=5 else 40
        base = Fraction(shield['absorbed']*rate,100)
        raw = event['raw_count_operand']
        if raw is not None:
            raw = _int(raw,0,10**6,'원시 카운트 피연산자')
        damage = damage_observation(event['damage'])
        shield['followup_used'] = True
        return dict(target_id=target, shield_instance_id=iid, skill_id=106507331 if rank>=5 else 106507311,
                    absorbed=shield['absorbed'], nominal_rate_percent=rate, exact_displayed_base=str(base),
                    raw_count_operand=raw, exact_raw_base=None if raw is None else str(base*(1+raw)),
                    damage_observation=damage, damage_formula_confirmed=False)

    def finish(self):
        if self.pending:
            raise ValueError('미완료 특수 보호막 흡수 관측')
        return dict(active_instance_id=self.active, summons=self.summons, shields=self.shields,
                    automatic_activation=False, automatic_expiry=False)
