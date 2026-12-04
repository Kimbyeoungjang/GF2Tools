"""Explicit per-hit Alva observations in the independent Makiatto ledger."""
from fractions import Fraction
from .receipts import _shape, _int, _bool
from .support_alva import (observed_ally_ice_effects, ally_ice_overlap_ids, observed_counter,
                           SHIELD_EFFECT_BY_RANK, compare_damage_shield, compare_shield_enhancements)
from .compound_damage_research import compare_observation
from ..combat_formula_research import _number

FIELD = 'alva_support_snapshot'


def support_proof(event, owner):
    """Validate a fresh recipient/provider snapshot, not a simulated team state."""
    spec = event[FIELD]
    _shape(spec, ('hit_occurrence', 'recipient_id', 'target_id', 'provider_rank',
                  'provider_hp', 'recipient_hp', 'shield_instances', 'effect', 'already_applied_buff_ids')
           + (('damage_offered',) if isinstance(spec, dict) and 'damage_offered' in spec else ()))
    if (_int(spec['hit_occurrence'], 1, 1000000, '지원 타격') != event['occurrence']
            or _int(spec['recipient_id'], 1, 1000000, '지원 대상') != owner
            or _int(spec['target_id'], 1, 1000000, '적 대상') != _int(event.get('target_id'), 1, 1000000, '공격 대상')):
        raise ValueError('동일 타격의 앨바 지원 관측 필요')
    rank = _int(spec['provider_rank'], 0, 6, '앨바 돌파')
    effect = spec['effect']
    if not isinstance(effect, dict):
        raise ValueError('앨바 효과 관측 필요')
    provider = _int(effect.get('provider_id'), 1, 1000000, '앨바 제공자')
    allies = {provider: dict(hp=_int(spec['provider_hp'], 1, 10**12, '앨바 체력')),
              owner: dict(hp=_int(spec['recipient_hp'], 1, 10**12, '수신자 체력'))}
    instances = spec['shield_instances']
    if not isinstance(instances, list) or len(instances) > 64:
        raise ValueError('수신자의 개별 보호막 관측 필요')
    indexed = {}
    for item in instances:
        _shape(item, ('instance_id', 'source_id', 'buff_id', 'amount'))
        iid = _int(item['instance_id'], 1, 1000000, '보호막 ID')
        _int(item['source_id'], 1, 1000000, '보호막 제공자')
        _int(item['buff_id'], 1, 10**10, '보호막 효과')
        amount = _number(item['amount'], '개별 보호막 잔량')
        if iid in indexed or not 0 < amount <= 10**12:
            raise ValueError('중복 또는 비활성 보호막 관측')
        indexed[iid] = dict(item, amount=str(amount))
    active = spec['already_applied_buff_ids']
    if (not isinstance(active, list) or len(active) > 256
            or any(type(b) is not int or not 1 <= b <= 10**10 for b in active)
            or len(active) != len(set(active))):
        raise ValueError('이미 반영된 효과 ID 목록 필요')
    proof = observed_ally_ice_effects(effect, dict(attacker_id=owner, target_id=event['target_id'], element='ice'),
                {provider: dict(doll_id=1065, rank=rank)}, allies, indexed)
    if set(active) & ally_ice_overlap_ids(proof):
        raise ValueError('앨바 효과 중복 합산 불가')
    result = dict(proof, hit_occurrence=event['occurrence'], snapshot_only=True, team_ledger_integrated=False)
    if 'damage_offered' in spec:
        if event['event'] not in ('chain_first_hit', 'chain_second_hit') or event.get('hit_observed') is not True:
            raise ValueError('명중한 한파의 상한 전 피해 관측만 지원')
        offered = _number(spec['damage_offered'], '상한 전 피해')
        lost = _int(event.get('hp_lost'), 0, 10**12, '체력 손실') + _int(event.get('shield_consumed'), 0, 10**12, '보호막 손실')
        if offered < lost:
            raise ValueError('상한 전 피해와 실제 손실 불일치')
        result['observed_damage_offered'] = str(offered)
    return result


def compare_chain_support(projection, hit):
    if 'observed_damage_offered' not in projection or not projection['ice_condition_complete']:
        return None
    receipt = dict(trigger_hit=hit['occurrence'], unit_id=projection['recipient_id'], target_id=hit['target_id'],
                   observed_damage_offered=projection['observed_damage_offered'])
    if projection['after'] is not None:
        return dict(before=compare_observation(projection['before'], receipt),
                    after=compare_observation(projection['after'], receipt),
                    critical_observed=hit['critical_observed'])
    return dict(before={k: compare_observation(v, receipt) for k,v in projection['before_branches'].items()},
                after={k: compare_observation(v, receipt) for k,v in projection['after_branches'].items()},
                critical_observed=hit['critical_observed'], first_critical_observed=None)



ALVA_EVENTS = frozenset(('alva_counter', 'alva_counter_damage', 'alva_shield_state', 'alva_shield_conversion'))


def damage_observation(spec):
    """Explicit hit losses and offered damage; never reconstruct overkill from loss."""
    _shape(spec, ('damage_offered', 'hp_lost', 'shield_consumed', 'critical_observed'))
    offered = _number(spec['damage_offered'], '상한 전 피해')
    hp = _int(spec['hp_lost'], 0, 10**12, '체력 손실')
    shield = _int(spec['shield_consumed'], 0, 10**12, '보호막 손실')
    critical = spec['critical_observed']
    if critical is not None:
        _bool(critical)
    if not hp+shield <= offered <= 10**12:
        raise ValueError('상한 전 피해와 실제 손실 불일치')
    return dict(observed_damage_offered=str(offered), hp_lost=hp, shield_consumed=shield,
                critical_observed=critical)


def compare_hit_damage(hit, damage, model):
    if model is None:
        return None
    result = compare_observation(model, dict(trigger_hit=hit['occurrence'], unit_id=hit['unit_id'],
        target_id=hit['target_id'], observed_damage_offered=damage['observed_damage_offered']))
    critical = damage['critical_observed']
    result['critical_observed'] = critical
    result['exact_observed_minus_selected'] = (None if critical is None else
        result['exact_observed_minus_critical' if critical else 'exact_observed_minus_normal'])
    return result


class AlvaBridge:
    """One observed provider; optional recipient shield continuity, no automatic triggers."""
    def __init__(self, owner):
        self.owner = owner
        self.identity = None
        self.counters = []
        self.shield = None
        self.retired = set()
        self.own_shield = None
        self.own_retired = set()

    def bind(self, provider, rank):
        identity = (_int(provider, 1, 1000000, '앨바 제공자'), _int(rank, 0, 6, '앨바 돌파'))
        if provider == self.owner or (self.identity is not None and identity != self.identity):
            raise ValueError('동일 전투의 단일 앨바 제공자 및 돌파 유지 필요')
        self.identity = identity

    def snapshot(self, proof, instances):
        self.bind(proof['provider_id'], proof['provider_rank'])
        if self.shield is None:
            return
        selected = [i for i in instances if i['buff_id'] in {v[0] for v in SHIELD_EFFECT_BY_RANK}]
        expected = self.shield
        if expected['amount'] == '0':
            valid = not selected
        else:
            valid = (len(selected) == 1 and selected[0]['instance_id'] == expected['instance_id']
                     and selected[0]['source_id'] == self.identity[0]
                     and selected[0]['buff_id'] == expected['buff_id']
                     and _number(selected[0]['amount'], '혹한 보호막') == _number(expected['amount'], '혹한 보호막'))
        if not valid:
            raise ValueError('혹한 보호막 원장과 타격 스냅샷 불일치')
        proof['shield_continuity_checked'] = True

    def update_shield(self, before, after, instance, *, own=False):
        current = self.own_shield if own else self.shield
        retired = self.own_retired if own else self.retired
        old = _number(before, '이전 혹한 보호막') if before is not None else None
        new = _number(after, '이후 혹한 보호막')
        if not 0 <= new <= 10**12 or (old is not None and not 0 <= old <= 10**12):
            raise ValueError('혹한 보호막 범위 오류')
        if (current is None) != (old is None) or (current is not None and old != _number(current['amount'], '혹한 보호막')):
            raise ValueError('혹한 보호막 전후 연속성 필요')
        previous = None if current is None else current['instance_id']
        if new == 0:
            if instance is not None:
                raise ValueError('잔량 0의 혹한 보호막 ID는 null 필요')
        else:
            _int(instance, 1, 1000000, '혹한 보호막 ID')
            if instance in retired or (previous is not None and instance != previous):
                raise ValueError('활성 혹한 보호막 ID 유지 및 제거 ID 재사용 금지')
        if previous is not None and instance is None:
            retired.add(previous)
        updated = dict(instance_id=instance, amount='0' if new == 0 else str(new),
                       buff_id=SHIELD_EFFECT_BY_RANK[self.identity[1]][0])
        if own:
            self.own_shield = updated
        else:
            self.shield = updated
        return dict(updated)

    def apply(self, event, turn, stack, actions, rows, *, counter_key_projection=None):
        n, kind = event['occurrence'], event['event']
        common = ('event', 'occurrence')
        if kind == 'alva_counter':
            _shape(event, common+('provider_rank', 'provider_hp', 'receipt'))
            p = event['receipt']
            if not isinstance(p, dict) or 'occurrence' in p or 'observed_state_after' in p:
                raise ValueError('독립 반격 관측 및 최종 피해 입력 필요')
            self.bind(p.get('unit_id'), event['provider_rank'])
            _int(event['provider_hp'], 1, 10**12, '앨바 체력')
            aid = _int(p.get('enemy_action_id'), 1, 1000000, '적 행동 ID')
            if not stack or stack[-1] != aid or _int(p.get('target_id'), 1, 1000000, '적 대상') != actions[aid]['enemy_id']:
                raise ValueError('현재 적 공격 및 동일 반격 대상 필요')
            instances = None
            if self.own_shield is not None:
                instances = {}
                if self.own_shield['instance_id'] is not None:
                    instances[self.own_shield['instance_id']] = dict(self.own_shield, source_id=self.identity[0])
            hit = observed_counter(dict(p, occurrence=n), self.identity[1], turn, self.counters, shield_instances=instances)
            if counter_key_projection is not None:
                original, stacks, base_attack = counter_key_projection
                baseline = observed_counter(dict(original, occurrence=n), self.identity[1], turn, self.counters, shield_instances=instances)
                hit['alva_attack_key_projection'] = dict(stacks=stacks, nominal_attack_bonus_permille=stacks*30,
                    base_attack=_number(base_attack,'기초 공격력'), pre_key_effective_attack=baseline['effective_attack'],
                    projected_effective_attack=hit['effective_attack'],
                    baseline_damage=baseline['research_damage'], stacking_confirmed=False, automatic_activation=False)
                if 'ice_effect_projection' in baseline:
                    hit['alva_attack_key_projection']['baseline_ice_projection'] = baseline['ice_effect_projection']
            self.counters.append(hit)
            return dict(counter=hit, action_id=aid)
        if kind == 'alva_counter_damage':
            _shape(event, common+('counter_occurrence', 'target_id', 'damage'))
            ref = _int(event['counter_occurrence'], 1, n-1, '반격 참조')
            if not rows or rows[-1]['event'] != 'alva_counter' or rows[-1]['occurrence'] != ref:
                raise ValueError('직전 반격의 단일 피해 관측 필요')
            hit = rows[-1]['counter']
            if not stack or stack[-1] != hit['enemy_action_id'] or _int(event['target_id'], 1, 1000000, '적 대상') != hit['target_id']:
                raise ValueError('반격 피해 대상 불일치')
            damage = damage_observation(event['damage'])
            result = dict(counter_occurrence=ref, target_id=hit['target_id'], damage=damage,
                          damage_comparison=compare_hit_damage(hit, damage, hit.get('research_damage')),
                          action_id=hit['enemy_action_id'], formula_id=hit['conversion_formula_id'])
            if 'ice_effect_projection' in hit:
                result['before_effect_comparison'] = compare_hit_damage(hit, damage, hit['ice_effect_projection']['before'])
            if 'alva_attack_key_projection' in hit:
                result['before_attack_key_comparison'] = compare_hit_damage(hit, damage, hit['alva_attack_key_projection']['baseline_damage'])
            return result
        if kind == 'alva_shield_state':
            _shape(event, common+('provider_id', 'provider_rank', 'recipient_id', 'before', 'after', 'instance_id'))
            self.bind(event['provider_id'], event['provider_rank'])
            recipient = _int(event['recipient_id'], 1, 1000000, '수신자')
            if recipient not in (self.owner, self.identity[0]):
                raise ValueError('마키아토 또는 앨바 혹한 보호막 관측 필요')
            own = recipient == self.identity[0]
            result = dict(shield=self.update_shield(event['before'], event['after'], event['instance_id'], own=own), external_observation=True)
            if own:
                result['recipient_id'] = recipient
            return result
        _shape(event, common+('damage_occurrence', 'recipient_id', 'before', 'after', 'instance_id', 'initial_attack')
               + (('enhancement_observation',) if 'enhancement_observation' in event else ()))
        ref = _int(event['damage_occurrence'], 1, n-1, '반격 피해 참조')
        recipient = _int(event['recipient_id'], 1, 1000000, '수신자')
        if self.identity is None or recipient not in (self.owner, self.identity[0]):
            raise ValueError('검토된 혹한 보호막 수신자 필요')
        own = recipient == self.identity[0]
        previous = rows[-1] if rows else {}
        # One contiguous conversion per recipient for a single observed damage.
        if previous.get('event') == 'alva_shield_conversion':
            if previous.get('damage_occurrence') != ref or previous.get('recipient_id', self.owner) == recipient:
                raise ValueError('동일 반격의 수신자별 단일 전환 필요')
            if Fraction(_number(event['initial_attack'], '앨바 기초 공격력')) != Fraction(previous['conversion_comparison']['exact_initial_attack']):
                raise ValueError('동일 반격의 제공자 기초 공격력 일치 필요')
            previous = rows[-2]
        if (previous.get('event') != 'alva_counter_damage' or previous.get('occurrence') != ref
                or (self.own_shield if own else self.shield) is None or event['before'] is None
                or not stack or stack[-1] != previous['action_id']):
            raise ValueError('직전 반격 피해 및 기존 혹한 보호막 관측 필요')
        damage = previous['damage']
        rank = self.identity[1]
        comparison = compare_damage_shield(rank, SHIELD_EFFECT_BY_RANK[rank][0], previous['formula_id'],
            event['initial_attack'], event['before'], event['after'], damage['observed_damage_offered'],
            damage['hp_lost']+damage['shield_consumed'])
        if _number(event['after'], '혹한 보호막') < _number(event['before'], '혹한 보호막'):
            raise ValueError('반격 피해 전환의 보호막 감소는 별도 관측 필요')
        if 'enhancement_observation' in event:
            enhancement = compare_shield_enhancements(comparison, event['enhancement_observation'])
            comparison['enhancement_comparison'] = enhancement
            candidates = {f'base_{k}': v for k, v in comparison['candidates'].items()}
            candidates.update({f'enhanced_{k}': v for k, v in enhancement['candidates'].items()})
            # Distinct labels may predict the same amount, especially at the cap.
            groups = {}
            for label, candidate in candidates.items():
                groups.setdefault(candidate['exact_capped_gain'], []).append(label)
            matches = [label for label, candidate in candidates.items() if candidate['exact_match']]
            comparison['candidate_resolution'] = dict(prediction_groups=groups, matched_candidate_ids=matches,
                status='no_match' if not matches else 'unique_match' if len(matches) == 1 else 'ambiguous_match',
                runtime_confirmed=False)
        result = dict(shield=self.update_shield(event['before'], event['after'], event['instance_id'], own=own),
                      damage_occurrence=ref, conversion_comparison=comparison, automatic_activation=False)
        if own:
            result['recipient_id'] = recipient
        return result
