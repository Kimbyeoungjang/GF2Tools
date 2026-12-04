"""Observed ally survival and Persona state on the existing sequence clock.

Nominal receipts never mutate observed HP or shields by themselves. A caller
must supply actual observed changes; no shield priority or healing formula is
inferred. This ledger is not coupled to enemy-target expected damage.
"""
from decimal import localcontext

from .buff_receipts import _nonnegative
from .mechanics import resolve_doll_mechanics
from .receipts import _int, _shape
from .shield_ledger import SHIELD_INSTANCE_EVENTS, ShieldLedger, validate_hit_shield_link

SURVIVAL_EVENTS = frozenset(('ally_state_start', 'ally_damage_observed', 'ally_shield_observed',
                             'team_shield_grant', 'team_heal', 'ally_heal_overflow_observed', 'lainie_state_start',
                             'lainie_summon', 'lainie_round_end', 'lainie_remove', 'lainie_gain')) | SHIELD_INSTANCE_EVENTS


# These are independent observations, not verified skill activation receipts.
SEARCH_SURVIVAL_EVENTS = (SHIELD_INSTANCE_EVENTS - {'ally_shield_instances_start'}) | {'ally_heal_overflow_observed'}


def validate_search_survival(event, *, actor=None, roster=None):
    """Validate the local template envelope; replay checks live previous values."""
    kind = event.get('event')
    common = ('event', 'unit_id')
    if kind == 'ally_shield_instance_grant':
        _shape(event, common + ('instance', 'amount_before') + tuple(k for k in ('nominal_operands', 'nominal_from_previous_hit') if k in event))
        item = event['instance']
        _shape(item, ('instance_id', 'buff_id', 'source_id', 'amount'))
        _int(item['instance_id'], 1, 10**12, '보호막 인스턴스')
        _int(item['buff_id'], 1, 10**12, '보호막 버프')
        source = _int(item['source_id'], 1, 1000000, '보호막 제공자')
        if actor is not None and source != actor:
            raise ValueError('행동 템플릿의 보호막 제공자는 행동 인형 필요')
        if roster is not None and source not in roster:
            raise ValueError('등록 보호막 제공자 필요')
        if not _nonnegative(item['amount'], '보호막 양'):
            raise ValueError('양수 보호막 필요')
        _nonnegative(event['amount_before'], '부여 전 보호막')
        if 'nominal_from_previous_hit' in event:
            if actor is None:
                raise ValueError('턴 경계에는 직전 타격 참조 불가')
            validate_hit_shield_link(event)
    elif kind in ('ally_shield_instances_damage', 'ally_shield_instances_remove'):
        damage = kind == 'ally_shield_instances_damage'
        _shape(event, common + ('changes', 'hp_lost') if damage else common + ('changes',))
        changes = event['changes']
        if type(changes) is not list or len(changes) > 128 or (not damage and not changes):
            raise ValueError('개별 보호막 변화 목록 오류')
        if damage and not _nonnegative(event['hp_lost'], '관측 체력 감소') and not changes:
            raise ValueError('빈 피해 관측 금지')
        seen = set()
        for change in changes:
            _shape(change, ('instance_id', 'amount_before', 'amount_after'))
            iid = _int(change['instance_id'], 1, 10**12, '보호막 인스턴스')
            before = _nonnegative(change['amount_before'], '직전 보호막')
            after = _nonnegative(change['amount_after'], '잔여 보호막')
            if iid in seen or after >= before:
                raise ValueError('중복 보호막 또는 감소량 불일치')
            seen.add(iid)
    elif kind == 'ally_heal_overflow_observed':
        _shape(event, common + ('target_id', 'hp_offered', 'hp_recovered', 'confirmed_no_overlap'))
        target = _int(event['target_id'], 1, 1000000, '회복 대상')
        if roster is not None and target not in roster:
            raise ValueError('등록 회복 대상 필요')
        offered = _nonnegative(event['hp_offered'], '회복 시도량')
        recovered = _nonnegative(event['hp_recovered'], '회복 적용량')
        if event['confirmed_no_overlap'] is not True or recovered > offered:
            raise ValueError('독립 회복 관측 및 유효 회복량 필요')
    else:
        raise ValueError('검토된 생존 관측 필요')
    unit = _int(event['unit_id'], 1, 1000000, '관측 아군')
    if roster is not None and unit not in roster:
        raise ValueError('등록 관측 아군 필요')
    if kind == 'ally_heal_overflow_observed' and actor is not None and unit != actor:
        raise ValueError('행동 템플릿의 회복 제공자는 행동 인형 필요')


def survival_observation_snapshot(state):
    """Preserve optional instance identity and overflow evidence in search snapshots."""
    result = {}
    if 'shield_instance_ledger' in state:
        result['shield_instance_ledger'] = state['shield_instance_ledger']
    overflows = []
    for row in state['trace']:
        changes = [c for c in row.get('observed_changes', []) if 'derived_hp_overflow' in c]
        if changes:
            overflows.append(dict(occurrence=row['occurrence'], unit_id=row['unit_id'], event=row['event'], observed_changes=changes))
    if overflows:
        result['heal_overflow_observations'] = overflows
    return result


class TeamSurvival:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.allies = {}
        self.lainie = {}
        self.summon_streams = {}
        self.shields = []
        self.heals = []
        self.shield_instances = ShieldLedger(revision, roster)

    def _unit(self, value):
        u = _int(value, 1, 1000000, '아군 ID')
        if u not in self.roster:
            raise ValueError('제대 내 아군만 지원')
        return u

    def _state(self, value):
        u = self._unit(value)
        if u not in self.allies:
            raise ValueError('아군 체력/보호막 초기 관측 필요')
        return u, self.allies[u]

    def _receipt(self, u, mechanic, state):
        m = self.roster[u]
        return resolve_doll_mechanics(revision=self.revision, doll_id=m['doll_id'], rank=m['rank'],
                                      mechanic=mechanic, state=state)['result']

    def apply(self, e, turn, *, previous_event=None):
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        with localcontext() as ctx:
            ctx.prec = 256
            return self._apply(e, previous_event=previous_event)

    def _apply(self, e, *, previous_event=None):
        kind, n = e['event'], e['occurrence']
        common = ('event', 'occurrence')
        if kind in SHIELD_INSTANCE_EVENTS:
            u, row = self._state(e.get('unit_id'))
            return self.shield_instances.apply(e, u, row, previous_event=previous_event)
        if kind == 'ally_state_start':
            _shape(e, common + ('unit_id', 'max_hp', 'hp', 'shield'))
            u = self._unit(e['unit_id'])
            hp, maximum, shield = (_nonnegative(e[k], k) for k in ('hp', 'max_hp', 'shield'))
            if u in self.allies or not 0 < maximum or hp > maximum:
                raise ValueError('초기 생존 상태 오류 또는 중복')
            self.allies[u] = dict(hp=hp, max_hp=maximum, shield=shield)
            return dict(unit_id=u, state=dict(self.allies[u]))
        if kind == 'ally_damage_observed':
            _shape(e, common + ('unit_id', 'hp_lost', 'shield_consumed'))
            u, row = self._state(e['unit_id'])
            self.shield_instances.require_aggregate_only(u)
            hp = _nonnegative(e['hp_lost'], '관측 체력 감소')
            shield = _nonnegative(e['shield_consumed'], '관측 보호막 감소')
            if row['hp'] == 0 or hp > row['hp'] or shield > row['shield'] or hp + shield == 0:
                raise ValueError('관측 피해와 잔여 상태 불일치')
            # Do not assume absorption priority, including shield-bypass damage.
            before = dict(row)
            row['hp'] -= hp
            row['shield'] -= shield
            return dict(unit_id=u, before=before, after=dict(row), observed_hp_lost=hp,
                        observed_shield_consumed=shield)
        if kind == 'ally_shield_observed':
            _shape(e, common + ('unit_id', 'shield_after'))
            u, row = self._state(e['unit_id'])
            self.shield_instances.require_aggregate_only(u)
            amount = _nonnegative(e['shield_after'], '관측 잔여 보호막')
            if amount >= row['shield']:
                raise ValueError('보호막 만료/제거 관측은 감소만 허용; 부여는 별도 사건')
            before = dict(row)
            row['shield'] = amount
            return dict(unit_id=u, before=before, after=dict(row))
        if kind == 'team_shield_grant':
            _shape(e, common + ('unit_id', 'skill_id', 'source_basis_value', 'confirmed_other_allies', 'recipients'))
            u = self._unit(e['unit_id'])
            if u in self.allies and self.allies[u]['hp'] == 0:
                raise ValueError('사망한 제공자')
            count = _int(e['confirmed_other_allies'], 0, len(self.roster)-1, '확인된 다른 아군 수')
            recipients = e['recipients']
            if not isinstance(recipients, list) or not 1 <= len(recipients) <= len(self.roster):
                raise ValueError('관측 보호막 대상 필요')
            targets, observations = [], {}
            for item in recipients:
                _shape(item, ('target_id', 'shield_after'))
                target, row = self._state(item['target_id'])
                self.shield_instances.require_aggregate_only(target)
                if target in observations or row['hp'] == 0:
                    raise ValueError('중복 또는 사망한 보호막 대상')
                targets.append(dict(target_id=target, target_max_hp=row['max_hp']))
                observations[target] = _nonnegative(item['shield_after'], '관측 부여 후 보호막')
            receipt = self._receipt(u, 'shield_receipts', dict(skill_id=e['skill_id'], source_id=u,
                                    source_basis_value=e['source_basis_value'], recipients=targets,
                                    confirmed_other_allies=count))
            changes = []
            for target, amount in observations.items():
                row = self.allies[target]
                changes.append(dict(target_id=target, shield_before=row['shield'], shield_after=amount))
                row['shield'] = amount
            result = dict(occurrence=n, unit_id=u, nominal_receipt=receipt, observed_changes=changes)
            self.shields.append(result)
            return result
        if kind == 'ally_heal_overflow_observed':
            _shape(e, common + ('unit_id', 'target_id', 'hp_offered', 'hp_recovered', 'confirmed_no_overlap'))
            u = self._unit(e['unit_id'])
            target, row = self._state(e['target_id'])
            if e['confirmed_no_overlap'] is not True or self.allies.get(u, {}).get('hp') == 0:
                raise ValueError('독립 회복 관측 및 생존 제공자 필요')
            overflow = self._overflow(row, e['hp_offered'], e['hp_recovered'])
            change = self._observed_heal(target, e['hp_recovered'])
            change.update(overflow)
            return dict(unit_id=u, observed_changes=[change])
        if kind == 'team_heal':
            _shape(e, common + ('unit_id', 'skill_id', 'command_index', 'basis_value', 'recipients'))
            u = self._unit(e['unit_id'])
            if u in self.allies and self.allies[u]['hp'] == 0:
                raise ValueError('사망한 치료 제공자')
            recipients = e['recipients']
            if not isinstance(recipients, list) or not 1 <= len(recipients) <= len(self.roster):
                raise ValueError('관측 치료 대상 필요')
            amounts = {}
            overflows = {}
            for item in recipients:
                _shape(item, ('target_id', 'hp_recovered') + (('hp_offered',) if isinstance(item, dict) and 'hp_offered' in item else ()))
                target, row = self._state(item['target_id'])
                amount = _nonnegative(item['hp_recovered'], '관측 회복량')
                if target in amounts or row['hp'] == 0 or amount > row['max_hp']-row['hp']:
                    raise ValueError('중복/사망/최대 체력 초과 치료')
                amounts[target] = amount
                if 'hp_offered' in item:
                    overflows[target] = self._overflow(row, item['hp_offered'], amount)
            receipt = self._receipt(u, 'direct_receipts', dict(skill_id=e['skill_id'], receipts=[
                dict(command_index=e['command_index'], target_ids=list(amounts), basis_value=e['basis_value'])]))
            if receipt['components'][0]['kind'] != 'heal_nominal':
                raise ValueError('검토된 직접 치료 명령 필요')
            changes = []
            for target, amount in amounts.items():
                row = self.allies[target]
                changes.append(dict(target_id=target, hp_before=row['hp'], hp_after=row['hp']+amount,
                                    observed_hp_recovered=amount))
                changes[-1].update(overflows.get(target, {}))
                row['hp'] += amount
            result = dict(occurrence=n, unit_id=u, nominal_receipt=receipt, observed_changes=changes)
            self.heals.append(result)
            return result
        return self._summon(e, common)

    def _summon(self, e, common):
        kind, n = e['event'], e['occurrence']
        u = self._unit(e.get('unit_id'))
        if self.roster[u]['doll_id'] != 1058:
            raise ValueError('레이니 대상 필요')
        if kind == 'lainie_state_start':
            fields = ('initial_points', 'point_cap', 'initial_summon_present')
            _shape(e, common + ('unit_id',) + fields)
            if u in self.summon_streams:
                raise ValueError('레이니 초기 상태 중복')
            self.summon_streams[u] = dict(**{k:e[k] for k in fields}, events=[])
        else:
            if u not in self.summon_streams:
                raise ValueError('레이니 초기 상태 필요')
            rules = {'lainie_summon': ('confirmed_summon', ('skill_id',)),
                     'lainie_round_end': ('confirmed_round_end', ('round', 'observed_remaining_if_shortfall')),
                     'lainie_remove': ('confirmed_summon_removed', ()),
                     'lainie_gain': ('confirmed_external_gain', ('points',))}
            sub, fields = rules[kind]
            _shape(e, common + ('unit_id',) + fields)
            if kind == 'lainie_summon' and u in self.allies and self.allies[u]['hp'] == 0:
                raise ValueError('사망한 소환자')
            self.summon_streams[u]['events'].append(dict(event=sub, occurrence=n, **{k:e[k] for k in fields}))
        self.lainie[u] = self._receipt(u, 'summon_replay', self.summon_streams[u])
        state = self.lainie[u]
        return dict(unit_id=u, points=state['points'], summon_present=state['summon_present'],
                    receipt=state['events'][-1] if state['events'] else None,
                    **({'shortfall_observed': e['observed_remaining_if_shortfall'] is not None}
                       if kind=='lainie_round_end' else {}))

    def apply_chain_heal(self, event):
        unit, row = self._state(event['recipient_id'])
        if _nonnegative(event['hp_before'], '직전 체력') != row['hp']:
            raise ValueError('연쇄 회복 직전 체력 불일치')
        return self._observed_heal(unit, event['hp_recovered'])

    def apply_extra_heal(self, unit, recovered):
        """Observed extra-slot recovery, independent of nominal formula."""
        return self._observed_heal(unit, recovered)

    def apply_remolding_heal(self, unit, recovered):
        """Apply a separately verified dynamic-heal observation, not its nominal value."""
        return self._observed_heal(unit, recovered)

    @staticmethod
    def _overflow(row, offered, recovered):
        # Offered means the observed post-modifier amount immediately before HP cap.
        offered = _nonnegative(offered, '상한 적용 전 관측 회복량')
        recovered = _nonnegative(recovered, '관측 회복량')
        if not row['hp'] or recovered != min(offered, row['max_hp'] - row['hp']):
            raise ValueError('상한 적용 전 회복량과 실제 회복량 불일치')
        return dict(observed_hp_offered=offered, derived_hp_overflow=offered-recovered)

    def _observed_heal(self, unit, recovered):
        _, row = self._state(unit)
        with localcontext() as ctx:
            ctx.prec = 256
            amount = _nonnegative(recovered, '관측 회복량')
            if row['hp'] == 0 or amount > row['max_hp']-row['hp']:
                raise ValueError('사망 또는 최대 체력 초과 치료')
            before = row['hp']
            row['hp'] += amount
            return dict(target_id=unit, hp_before=before, hp_after=row['hp'], observed_hp_recovered=amount)

    def result(self):
        return dict(**self.shield_instances.result(), ally_survival_states=self.allies, lainie_states=self.lainie,
                    team_shield_receipts=self.shields, team_heal_receipts=self.heals,
                    survival_scope=('Observed ally HP and explicit per-instance/aggregate shield ledger. No automatic stacking, absorption or expiry.' if self.shield_instances.units else
                                    'Observed ally HP and aggregate shield ledger only. Nominal grant/heal receipts are separate; no automatic stacking, absorption, revival, stability, targeting, attack or upkeep inference. Persona round end is explicit, not team turn start.'))
