"""Single-cast Alva ultimate observations, including explicit multi-target receipts."""
from decimal import Decimal, localcontext
from fractions import Fraction
from .receipts import _shape, _int, _bool
from . import support_alva
from .alva_ultimate import ultimate_observations, ultimate_conversions
from .alva_attacks import echo_observations, direct_attack_observations


class UltimateBridge:
    def __init__(self, bridge):
        self.bridge = bridge
        self.points = None
        self.cap = None
        self.casts = []
        self.multi_casts = []
        self.echo_casts = []
        self.echo_summons = set()

    def resource(self, event):
        _shape(event, ('event', 'occurrence', 'provider_id', 'provider_rank', 'point_cap', 'before', 'after'))
        self.bridge.bind(event['provider_id'], event['provider_rank'])
        cap = _int(event['point_cap'], 1, 1000, '앨바 지수 상한')
        before = None if event['before'] is None else _int(event['before'], 0, cap, '앨바 이전 지수')
        after = _int(event['after'], 0, cap, '앨바 이후 지수')
        if before != self.points or (self.cap is not None and cap != self.cap):
            raise ValueError('앨바 지수 연속성 또는 상한 불일치')
        self.cap, self.points = cap, after
        return dict(before=before, after=after, point_cap=cap, external_observation=True)

    def cast(self, event, vitals):
        _shape(event, ('event', 'occurrence', 'provider_rank', 'provider_hp', 'receipt',
                       'single_target_observed', 'shield_instances_after', 'ally_gain'))
        if not _bool(event['single_target_observed']):
            raise ValueError('단일 대상 결전기 관측만 지원')
        _int(event['provider_hp'], 1, 10**12, '앨바 체력')
        p = event['receipt']
        if not isinstance(p, dict):
            raise ValueError('결전기 관측 필요')
        self.bridge.bind(p.get('provider_id'), event['provider_rank'])
        provider, rank = self.bridge.identity
        if p.get('target_id') in (provider, self.bridge.owner):
            raise ValueError('아군을 적으로 사용 불가')
        if self.points is None or p.get('points_before') != self.points:
            raise ValueError('직전 앨바 지수 관측 필요')
        result = ultimate_observations(support_alva, {10650401 if rank < 2 else 10650402}, p, rank)
        self.apply_conversions(p['conversions'], result['conversions'], event['shield_instances_after'])
        result['ally_gain'] = self.ally_gain(event['ally_gain'], vitals, rank)
        self.points = 0
        self.casts.append(event['occurrence'])
        result['points_before'] = p['points_before']
        result['points_after'] = 0
        result['single_target_observed'] = True
        return result

    def apply_conversions(self, sources, rows, instances):
        provider, _ = self.bridge.identity
        if not isinstance(instances, list) or len(instances) > 2:
            raise ValueError('수신자별 보호막 ID 관측 필요')
        by_recipient = {}
        for item in instances:
            _shape(item, ('recipient_id', 'instance_id'))
            rid = _int(item['recipient_id'], 1, 1000000, '수신자')
            if rid in by_recipient or rid not in (provider, self.bridge.owner):
                raise ValueError('중복 또는 미지원 수신자')
            by_recipient[rid] = item['instance_id']
        if set(by_recipient) != {r['recipient_id'] for r in rows}:
            raise ValueError('모든 보호막 전환과 ID 대응 필요')
        for source, output in zip(sources, rows):
            rid = output['recipient_id']
            output['shield'] = self.bridge.update_shield(source['before'], source['after'], by_recipient[rid], own=rid == provider)
        return rows

    def ally_gain(self, gain, vitals, rank):
        if gain is not None:
            _shape(gain, ('recipient_id', 'points_before', 'points_after', 'isolated_gain_observed'))
            if (rank < 2 or vitals is None or _int(gain['recipient_id'], 1, 1000000, '빙결 아군') != self.bridge.owner
                    or not _bool(gain['isolated_gain_observed'])):
                raise ValueError('2돌 이상 및 추적 중인 다른 빙결 아군의 분리된 지수 회복 필요')
            before, after = vitals.point_change(gain)
            if after < before:
                raise ValueError('지수 감소는 별도 관측 필요')
            expected = min(vitals.cap, before+1)
            return dict(recipient_id=self.bridge.owner, points_before=before, points_after=after,
                nominal_gain=1, nominal_after=expected, observed_minus_nominal=after-expected)
        return None

    def multi_cast(self, event, vitals):
        _shape(event, ('event', 'occurrence', 'provider_rank', 'provider_hp', 'cast', 'hits',
                       'conversion_mode', 'aggregate_conversions', 'aggregate_shield_instances_after', 'ally_gain'))
        _int(event['provider_hp'], 1, 10**12, '앨바 체력')
        header = event['cast']
        _shape(header, ('skill_id', 'provider_id', 'points_before', 'points_after', 'spent_points',
                        'isolated_spend_observed', 'raw_potential_operand', 'panel'))
        self.bridge.bind(header['provider_id'], event['provider_rank'])
        provider, rank = self.bridge.identity
        if self.points is None or header['points_before'] != self.points:
            raise ValueError('직전 앨바 지수 관측 필요')
        hits = event['hits']
        if not isinstance(hits, list) or not 2 <= len(hits) <= 64:
            raise ValueError('다중 대상 결전기 2~64개 대상 관측 필요')
        mode = event['conversion_mode']
        if mode not in ('per_target', 'cast_total'):
            raise ValueError('분리 관측된 대상별 또는 시전 합계 보호막 전환 필요')
        if mode == 'per_target' and (event['aggregate_conversions'] != [] or event['aggregate_shield_instances_after'] != []):
            raise ValueError('대상별 및 시전 합계 전환 혼용 불가')
        seen, rows, attacks = set(), [], set()
        for index, hit in enumerate(hits, 1):
            _shape(hit, ('target_id', 'distance', 'target_defense', 'weakness_count', 'cover_multiplier',
                         'effects', 'damage', 'conversions', 'shield_instances_after', 'target_after'))
            target = _int(hit['target_id'], 1, 1000000, '결전기 대상')
            if target in seen or target in (provider, self.bridge.owner):
                raise ValueError('동일 시전의 적 대상 중복 또는 아군 공격 불가')
            seen.add(target)
            if mode == 'cast_total' and (hit['conversions'] != [] or hit['shield_instances_after'] != []):
                raise ValueError('시전 합계 전환에 대상별 전환 혼용 불가')
            receipt = dict(header, **{k: v for k, v in hit.items() if k not in ('shield_instances_after', 'target_after')})
            result = ultimate_observations(support_alva, {10650401 if rank < 2 else 10650402}, receipt, rank)
            # The per-hit receipt reuses the cast coefficient, not its resource grant.
            result.pop('nominal_other_ice_ally_gain')
            for c in result['conversions']:
                attacks.add(Fraction(c['comparison']['exact_initial_attack']))
            self.apply_conversions(hit['conversions'], result['conversions'], hit['shield_instances_after'])
            rows.append(dict(hit_index=index, ultimate=result))
        with localcontext() as ctx:
            ctx.prec = 256
            offered = sum(Decimal(r['ultimate']['damage_observation']['observed_damage_offered']) for r in rows)
        applied = sum(r['ultimate']['damage_observation']['hp_lost'] + r['ultimate']['damage_observation']['shield_consumed'] for r in rows)
        conversions = ultimate_conversions(rank, event['aggregate_conversions'], seen, str(offered), applied)
        for c in conversions:
            attacks.add(Fraction(c['comparison']['exact_initial_attack']))
        if len(attacks) > 1:
            raise ValueError('동일 결전기 시전의 제공자 기초 공격력 불일치')
        self.apply_conversions(event['aggregate_conversions'], conversions, event['aggregate_shield_instances_after'])
        gain = self.ally_gain(event['ally_gain'], vitals, rank)
        self.points = 0
        self.casts.append(event['occurrence'])
        self.multi_casts.append(event['occurrence'])
        return dict(skill_id=header['skill_id'], provider_id=provider, points_before=header['points_before'], points_after=0,
                    spent_points=header['spent_points'], raw_potential_operand=header['raw_potential_operand'],
                    hit_count=len(rows), hits=rows, conversion_mode=mode, conversions=conversions, ally_gain=gain,
                    total_observed_offered=str(offered), total_applied=applied,
                    nominal_other_ice_ally_gain=1 if rank>=2 else 0,
                    automatic_activation=False, conversion_order_confirmed=False, damage_scoring=False,
                    source_single_target=True, multi_target_runtime_confirmed=False)

    def echo(self, event, *, tracked_stacks=None, stack_cap=None):
        _shape(event, ('event','occurrence','provider_rank','provider_hp','receipt','target_afters'))
        _int(event['provider_hp'],1,10**12,'앨바 체력')
        p = event['receipt']
        if not isinstance(p,dict):
            raise ValueError('서리의 메아리 관측 필요')
        self.bridge.bind(p.get('provider_id'),event['provider_rank'])
        _, rank = self.bridge.identity
        if self.points is None or p.get('points_before') != self.points or p.get('point_cap') != self.cap:
            raise ValueError('직전 앨바 지수 및 상한 관측 필요')
        result = echo_observations(support_alva, set(support_alva.SKILL_TERMS), p, rank, tracked_stacks=tracked_stacks, stack_cap=stack_cap)
        if any(h['attack']['target_id'] == self.bridge.owner for h in result['hits']):
            raise ValueError('아군 공격 불가')
        instance = result['summon_instance_id']
        if instance in self.echo_summons:
            raise ValueError('소환 인스턴스 중복')
        if not isinstance(event['target_afters'],list) or len(event['target_afters']) != result['hit_count']:
            raise ValueError('대상별 타격 후 상태 필요')
        self.echo_summons.add(instance)
        self.points = result['points_after']
        self.echo_casts.append(event['occurrence'])
        return result

    def direct(self, event):
        _shape(event, ('event','occurrence','provider_rank','provider_hp','receipt'))
        _int(event['provider_hp'],1,10**12,'앨바 체력')
        p = event['receipt']
        if not isinstance(p,dict):
            raise ValueError('앨바 공격 관측 필요')
        self.bridge.bind(p.get('provider_id'),event['provider_rank'])
        _, rank = self.bridge.identity
        result = direct_attack_observations(support_alva,set(support_alva.DIRECT_RECEIPTS),p,rank)
        if result['target_id'] == self.bridge.owner:
            raise ValueError('아군 공격 불가')
        return result

    def finish(self):
        return dict(point_cap=self.cap, current_points=self.points, cast_occurrences=self.casts,
                    automatic_activation=False, multi_target_supported=True, multi_cast_occurrences=self.multi_casts,
                    **(dict(echo_cast_occurrences=self.echo_casts) if self.echo_casts else {}))
