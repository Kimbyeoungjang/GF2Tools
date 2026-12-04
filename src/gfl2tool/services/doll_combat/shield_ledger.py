"""Explicit per-instance ally shield observations, reconciled with aggregate HP/shield."""
from decimal import Decimal
from fractions import Fraction

from .buff_receipts import _nonnegative
from .receipts import _int, _shape
from .shield_components import calculate_shield_component
from .support_alva import SHIELD_DAMAGE_CONVERSIONS, SHIELD_EFFECT_BY_RANK, compare_damage_shield, enhancement_rates, compare_shield_enhancements, COUNTER_EVENT

DAMAGE_RECORD_SHIELD = 6000221

SHIELD_INSTANCE_EVENTS = frozenset(('ally_shield_instances_start', 'ally_shield_instance_grant',
                                    'ally_shield_instances_damage', 'ally_shield_instances_remove'))


def validate_hit_shield_link(event):
    """Validate reviewed damage links without asserting runtime conversion."""
    link = event['nominal_from_previous_hit']
    if event['instance']['buff_id'] in {r[0] for r in SHIELD_EFFECT_BY_RANK}:
        _shape(link, ('formula_id', 'initial_attack', 'confirmed_mapping')
               + (('enhancement_observation',) if 'enhancement_observation' in link else ()))
        if 'enhancement_observation' in link:
            enhancement_rates(link['enhancement_observation'])
        if ('nominal_operands' in event or link['confirmed_mapping'] is not True
                or type(link['formula_id']) is not int or link['formula_id'] not in SHIELD_DAMAGE_CONVERSIONS
                or not _nonnegative(link['initial_attack'], '앨바 초기 공격력')):
            raise ValueError('앨바 피해 보호막 관측 확인 필요')
        return
    _shape(link, ('basis', 'confirmed_mapping'))
    if ('nominal_operands' in event or event['instance']['buff_id'] != DAMAGE_RECORD_SHIELD
            or link['confirmed_mapping'] is not True or link['basis'] not in ('offered', 'applied')):
        raise ValueError('방어장 피해 참조 기준 및 독립 연결 확인 필요')


def _hit_shield_operands(event, previous):
    validate_hit_shield_link(event)
    state = event['instance']
    basis = event['nominal_from_previous_hit']['basis']
    field = 'observed_damage_' + basis
    if (not previous or previous.get('event') != 'enemy_hit_observed'
            or previous.get('unit_id') != state['source_id'] or 'summon_instance_id' in previous
            or field not in previous or 'derived_damage_overflow' not in previous):
        raise ValueError('직전 동일 제공자 비소환 타격의 상한 전 피해 관측 필요')
    return dict(amount_basis=previous[field]), dict(occurrence=previous['occurrence'], trigger_hit=previous['trigger_hit'],
                    source_id=state['source_id'], target_id=previous['target_id'], basis=basis,
                    observed_value=previous[field], runtime_binding_confirmed=False)


def _alva_hit_shield_comparison(event, previous, roster, active, unit):
    validate_hit_shield_link(event)
    item = event['instance']
    source = item['source_id']
    link = event['nominal_from_previous_hit']
    member = roster[source]
    if member['doll_id'] != 1065:
        raise ValueError('앨바 보호막 제공자 불일치')
    if previous and previous.get('event') == 'enemy_hit_observed':
        if (previous.get('unit_id') != source or 'summon_instance_id' in previous
                or 'derived_damage_overflow' not in previous):
            raise ValueError('직전 앨바 타격 관측 필요')
        provenance = dict(occurrence=previous['occurrence'], trigger_hit=previous['trigger_hit'],
                          source_id=source, target_id=previous['target_id'],
                          observed_offered=previous['observed_damage_offered'],
                          observed_applied=previous['observed_damage_applied'], recipients=[], hit_kind=previous['hit_kind'])
    elif previous and previous.get('event') == 'ally_shield_instance_grant':
        prior = previous.get('nominal_comparison') or {}
        provenance = prior.get('alva_hit_record_link')
        if (not provenance or provenance['source_id'] != source or prior['alva_conversion']['formula_id'] != link['formula_id']
                or Fraction(prior['alva_conversion']['exact_initial_attack']) != Fraction(_nonnegative(link['initial_attack'], '초기 공격력'))):
            raise ValueError('동일 앨바 타격의 연속 보호막 관측 필요')
    else:
        raise ValueError('직전 앨바 타격 또는 연속 부여 필요')
    if provenance.get('hit_kind') == COUNTER_EVENT and link['formula_id'] != (106505015 if member['rank']<4 else 106505025):
        raise ValueError('반격 관측의 돌파별 보호막 변환 수식 필요')
    if unit in provenance['recipients']:
        raise ValueError('동일 타격의 보호막 수신자 중복')
    if any(v['source_id'] == source and v['buff_id'] in {r[0] for r in SHIELD_EFFECT_BY_RANK}
           and v['instance_id'] != item['instance_id'] for v in active.values()):
        raise ValueError('수신자별 단일 앨바 특수 보호막 관측 필요')
    comparison = compare_damage_shield(member['rank'], item['buff_id'], link['formula_id'], link['initial_attack'],
                                       event['amount_before'], item['amount'],
                                       provenance['observed_offered'], provenance['observed_applied'])
    if 'enhancement_observation' in link:
        comparison['enhancement_comparison'] = compare_shield_enhancements(comparison, link['enhancement_observation'])
    return dict(alva_conversion=comparison, alva_hit_record_link=dict(provenance,
                recipients=provenance['recipients']+[unit], runtime_binding_confirmed=False))


class ShieldLedger:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.units = {}
        self.seen = set()
        self.transitions = []
        self.alva_initial_attack = {}

    def require_aggregate_only(self, unit):
        if unit in self.units:
            raise ValueError('개별 보호막 원장 활성: 개별 변화 관측 필요')

    def _instance(self, item):
        _shape(item, ('instance_id', 'buff_id', 'source_id', 'amount'))
        iid = _int(item['instance_id'], 1, 10**12, '보호막 인스턴스')
        bid = _int(item['buff_id'], 1, 10**12, '보호막 버프')
        source = _int(item['source_id'], 1, 1000000, '보호막 제공자')
        amount = _nonnegative(item['amount'], '보호막 양')
        if source not in self.roster or not amount:
            raise ValueError('제대 제공자 및 양수 보호막 필요')
        return iid, dict(instance_id=iid, buff_id=bid, source_id=source, amount=amount)

    def apply(self, event, unit, row, *, previous_event=None):
        kind = event['event']
        fields = ('event', 'occurrence', 'unit_id')
        before = dict(row)
        previous = self.units.get(unit)
        new_ids = set()
        comparison = None
        pinned_alva = None
        hp_lost = Decimal(0)
        if kind == 'ally_shield_instances_start':
            _shape(event, fields + ('instances',))
            items = event['instances']
            if previous is not None or type(items) is not list or len(items) > 128:
                raise ValueError('초기 보호막 목록 오류 또는 중복')
            active = {}
            for item in items:
                iid, state = self._instance(item)
                if iid in new_ids or iid in self.seen:
                    raise ValueError('보호막 인스턴스 ID 재사용')
                new_ids.add(iid)
                active[iid] = state
            if sum((v['amount'] for v in active.values()), Decimal(0)) != row['shield']:
                raise ValueError('초기 보호막 합계 불일치')
        else:
            if previous is None:
                raise ValueError('개별 보호막 초기 관측 필요')
            if sum((v['amount'] for v in previous.values()), Decimal(0)) != row['shield']:
                raise ValueError('개별 보호막과 총량 불일치')
            active = {k: dict(v) for k, v in previous.items()}
            if kind == 'ally_shield_instance_grant':
                extra = tuple(k for k in ('nominal_operands', 'nominal_from_previous_hit') if k in event)
                _shape(event, fields + ('instance', 'amount_before') + extra)
                iid, state = self._instance(event['instance'])
                amount_before = _nonnegative(event['amount_before'], '부여 전 보호막')
                old = active.get(iid)
                if not row['hp'] or (old is None and (iid in self.seen or amount_before)):
                    raise ValueError('사망 대상 또는 보호막 인스턴스 재사용')
                if old is not None and (old['amount'] != amount_before or any(old[k] != state[k] for k in ('buff_id', 'source_id'))):
                    raise ValueError('기존 보호막 식별자 또는 직전 양 불일치')
                if old is None:
                    new_ids.add(iid)
                active[iid] = state
                if len(active) > 128:
                    raise ValueError('활성 보호막 128개 초과')
                if 'nominal_from_previous_hit' in event and state['buff_id'] in {r[0] for r in SHIELD_EFFECT_BY_RANK}:
                    comparison = _alva_hit_shield_comparison(event, previous_event, self.roster, active, unit)
                    source = state['source_id']
                    value = Fraction(comparison['alva_conversion']['exact_initial_attack'])
                    if source in self.alva_initial_attack and self.alva_initial_attack[source] != value:
                        raise ValueError('앨바 초기 공격력 관측 불일치')
                    pinned_alva = source, value
                elif extra:
                    linked = 'nominal_from_previous_hit' in event
                    if linked:
                        operands, provenance = _hit_shield_operands(event, previous_event)
                    else:
                        operands = event['nominal_operands']
                    nominal = calculate_shield_component(revision=self.revision, buff_id=state['buff_id'],
                                                        operands=operands, confirmed=True)
                    cap = nominal['exact_nominal_cap']
                    comparison = dict(nominal=nominal, observed_delta_fraction=str(Fraction(state['amount'])-Fraction(amount_before)),
                                      observed_above_nominal_cap=None if cap is None else Fraction(state['amount']) > Fraction(cap))
                    if linked:
                        comparison['hit_record_link'] = provenance
                        comparison['observed_minus_nominal_fraction'] = str(Fraction(comparison['observed_delta_fraction']) - Fraction(nominal['exact_nominal_amount']))
            else:
                damage = kind == 'ally_shield_instances_damage'
                _shape(event, fields + ('changes', 'hp_lost') if damage else fields + ('changes',))
                changes = event['changes']
                if type(changes) is not list or len(changes) > 128 or (not damage and not changes):
                    raise ValueError('개별 보호막 변화 목록 오류')
                if damage:
                    hp_lost = _nonnegative(event['hp_lost'], '관측 체력 감소')
                    if not row['hp'] or hp_lost > row['hp'] or (not hp_lost and not changes):
                        raise ValueError('관측 피해와 잔여 체력 불일치')
                touched = set()
                for change in changes:
                    _shape(change, ('instance_id', 'amount_before', 'amount_after'))
                    iid = _int(change['instance_id'], 1, 10**12, '보호막 인스턴스')
                    b = _nonnegative(change['amount_before'], '직전 보호막')
                    a = _nonnegative(change['amount_after'], '잔여 보호막')
                    if iid in touched or iid not in active or active[iid]['amount'] != b or a >= b:
                        raise ValueError('중복/미활성 보호막 또는 감소량 불일치')
                    touched.add(iid)
                    if a:
                        active[iid]['amount'] = a
                    else:
                        del active[iid]
        total = sum((v['amount'] for v in active.values()), Decimal(0))
        if total > 10**9:
            raise ValueError('총 보호막 허용 범위 초과')
        after = dict(row, hp=row['hp']-hp_lost, shield=total)
        result = dict(occurrence=event['occurrence'], unit_id=unit, event=kind,
                      before=before, after=after, instances_before=list((previous or {}).values()),
                      instances_after=list(active.values()), nominal_comparison=comparison)
        if kind == 'ally_shield_instances_damage':
            result.update(observed_hp_lost=hp_lost, observed_shield_consumed=before['shield']-total)
        if pinned_alva is not None:
            self.alva_initial_attack[pinned_alva[0]] = pinned_alva[1]
        self.units[unit] = active
        self.seen.update(new_ids)
        row.update(after)
        self.transitions.append(result)
        return result

    def result(self):
        if not self.units:
            return {}
        return dict(shield_instance_ledger=dict(active_by_unit={u:list(v.values()) for u,v in self.units.items()},
                                               transitions=self.transitions, automatic_absorption=False,
                                               automatic_stacking=False, activation_confirmed=False))
