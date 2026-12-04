"""Optional Springfield imprint and isolated overflow damage observations."""
from fractions import Fraction

from .receipts import _shape, _int
from .springfield_talis import _id
from .springfield_overflow import _amount


class ImprintLedger:
    def __init__(self, provider, keys, hp, stability):
        self.provider = provider
        self.keys = keys
        self.hp = hp
        self.stability = stability
        self.active = None
        self.grant_turn = 0
        self.actions = set()
        self.seen = set()

    def process(self, e, turn, action, rows):
        kind = e['event']
        fields = ('event', 'occurrence', 'instance_id', 'buff_id', 'isolated_observed')
        _shape(e, fields + (('action_id', 'before', 'after') if kind == 'imprint_recover' else ()))
        instance = _id(e['instance_id'])
        if 901047 not in self.keys or e['isolated_observed'] is not True or type(e['buff_id']) is not int or e['buff_id'] != 301901:
            raise ValueError('각인 및 안정 회복 버프 관측 필요')
        if kind == 'imprint_remove':
            if self.active != instance:
                raise ValueError('활성 각인 제거 관측 필요')
            self.active = None
            return dict(instance_id=instance)
        if self.hp[self.provider][0] == 0 or self.provider not in self.stability:
            raise ValueError('생존 제공자 안정 원장 필요')
        before, cap = self.stability[self.provider]
        if kind == 'imprint_grant':
            at_start = bool(rows and (rows[-1]['event'] == 'insight_grant' or (rows[-1]['event'] == 'talis' and rows[-1]['receipt']['event'] == 'turn_start')))
            if not turn or self.grant_turn == turn or self.active is not None or instance in self.seen or before == cap or action is not None or not at_start:
                raise ValueError('턴 시작 안정 미충족 각인 관측 필요')
            self.active = instance
            self.seen.add(instance)
            self.grant_turn = turn
            return dict(instance_id=instance, nominal_duration=1)
        if self.active != instance or action is None or _id(e['action_id']) != action or action in self.actions or _int(e['before'], 0, cap, '안정 전') != before:
            raise ValueError('현재 행동의 각인 회복 관측 필요')
        after = _int(e['after'], before, cap, '안정 후')
        self.stability[self.provider] = (after, cap)
        self.actions.add(action)
        return dict(instance_id=instance, action_id=action, nominal_recovery=2, observed_recovery=after-before, candidate_error=after-min(cap,before+2))


class OverflowDamageLedger:
    def __init__(self, provider, hp, active, rank):
        self.provider = provider
        self.hp = hp
        self.active = active
        self.rank = rank
        self.records = {}
        self.hits = set()

    def remember(self, recipient, instance, detail):
        self.records[(recipient, instance)] = detail

    def process(self, e, rows):
        _shape(e, ('event','occurrence','recipient_id','instance_id','target_id','element','source_kind','hit_id','base_damage','observed_damage','isolated_observed'))
        recipient, instance, target, hit = (_id(e[k]) for k in ('recipient_id','instance_id','target_id','hit_id'))
        mode, element = e['source_kind'], e['element']
        if recipient not in self.hp or self.hp[recipient][0] == 0 or target in self.hp or self.active.get(recipient) != instance or e['isolated_observed'] is not True or mode not in ('direct','external') or element not in ('physical','water','fire','ice','acid','electric'):
            raise ValueError('활성 넘치는 보살핌 수신자 및 타격 관측 필요')
        key = (mode, recipient, hit, target)
        if key in self.hits:
            raise ValueError('동일 타격 피해 비교 중복')
        if mode == 'direct':
            # Only adjacent comparisons are allowed: no intervening state change.
            prior = next((r for r in reversed(rows) if r['event'] != 'overflow_damage'), None)
            if prior is None or prior['event'] != 'direct_skill' or prior['occurrence'] != hit or recipient != self.provider:
                raise ValueError('직접 공격 발생 번호 및 직전 상태 필요')
            direct = prior['direct']
            expected = 'physical' if direct['skill_id'] == 10470101 else 'water'
            if element != expected or not any(h['target_id'] == target for h in direct['hit_observations']):
                raise ValueError('직접 공격 속성/대상 불일치')
        detail = self.records.get((recipient, instance))
        if detail is None:
            raise ValueError('동일 버프 인스턴스 회복 기록 필요')
        base = _amount(e['base_damage'], '분리 지원 전 피해')
        actual = _amount(e['observed_damage'], '분리 지원 후 피해')
        percentages = {k: Fraction(v['exact_percent']) for k,v in detail['models'].items()}
        if detail['exact_observed_bonus_percent'] is not None:
            percentages['observed_bonus'] = Fraction(detail['exact_observed_bonus_percent'])
        cap = 35 if self.rank == 0 else 70
        if any(p > cap for p in percentages.values()):
            raise ValueError('관측 피해 증가 상한 초과')
        models = {}
        for name, percent in percentages.items():
            applied = percent if element == 'water' else 0
            candidate = base*(1+applied/100)
            models[name] = dict(exact_applied_percent=str(applied), exact_damage_candidate=str(candidate), exact_signed_error=str(actual-candidate))
        self.hits.add(key)
        return dict(recipient_id=recipient, instance_id=instance, target_id=target, element=element, hit_id=hit, source_kind=mode, source_identity_verified=mode=='direct', record_occurrence=detail['occurrence'], exact_base_damage=str(base), exact_observed_damage=str(actual), models=models, damage_scoring=False, stacking_confirmed=False)
