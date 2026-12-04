"""Rank-bound observed callback components, not inferred support attacks."""
from decimal import Decimal, localcontext

from .extra_slot_attacks import EXTRA_ATTACK_EVENT, extra_attack_fields, observed_extra_attack
from .profile import _identity
from .callback_components import observed_single_callback_component
from .observed_attack_damage import observed_attack_damage, callback_context_fields, project_callback_damage
from .receipts import _int, _shape
from .status_callbacks import (STATUS_EVENT, STATUS_FIELDS, STATUS_FORECAST_EVENT, STATUS_FORECAST_FIELDS,
                               status_callback_component, status_callback_reference)
from .typed_callbacks import observed_typed_callback_component

TYPED_EVENT = 'typed_callback_observed'
CHILD_ATTACK_EVENT = 'cast_child_attack_observed'
COMMAND_ATTACK_EVENT = 'cast_command_attack_observed'
CHILD_ATTACK_FIELDS = ('edge_index','skill_id','attack_command_index','target_id','effective_attack','activation_observed')
TYPED_FIELDS = ('unit_id', 'target_id', 'buff_id', 'skill_id', 'effective_attack', 'activation_observed')
from .sentinel_peritya import OBSERVED_CALLBACK_REFERENCES
from .skill_graph import inspect_doll_skill_graph
from ..combat_formula_research import _number


def peritya_callback_component(*, revision, rank, buff_id, skill_id, effective_attack):
    """Verify the explicit observed buff -> field26 skill -> literal attack path."""
    _identity(revision, 1021, rank)
    introduced, root, buff, skill = OBSERVED_CALLBACK_REFERENCES[rank]
    if type(buff_id) is not int or type(skill_id) is not int or (buff_id, skill_id) != (buff, skill):
        raise ValueError('현재 돌파 페리티아의 검토된 콜백 참조 필요')
    graph = inspect_doll_skill_graph(revision=revision, doll_id=1021, rank=rank,
            root_type='rank_upgrade' if introduced == rank else 'rank_upgrade_history', root_id=root)
    nodes = {(n['record_type'], n['reference_id']): n for n in graph['nodes']}
    origin, attack_node = nodes.get(('buff', buff)), nodes.get(('skill', skill))
    if origin is None or attack_node is None or not any(
            e['field']==26 and e['target_type']=='skill' and e['target_id']==skill and e['traversable']
            for e in origin['edges']):
        raise ValueError('원본 버프 field26 콜백 참조 불일치')
    pow_args = attack_node['literal_pow_arguments']
    if attack_node['command_opcodes'].count(1)!=1 or len(pow_args)!=1 or pow_args[0]['raw_value']!=500:
        raise ValueError('검토된 콜백 단일 피해 계수 불일치')
    attack = _number(effective_attack, '관측 유효 공격력')
    if attack < 0:
        raise ValueError('유효 공격력 범위 오류')
    with localcontext() as ctx:
        ctx.prec = 256
        nominal = attack * Decimal(pow_args[0]['raw_value']) / 1000
    return dict(doll_id=1021, rank=rank, grade_reference_id=root, introduced_rank=introduced,
                buff_id=buff, skill_id=skill, raw_pow=pow_args[0]['raw_value'],
                attack_command_index=pow_args[0]['command_index'], nominal_attack_component=nominal,
                stability_arguments=attack_node['opcode2_operands'],
                opcode7_operands=attack_node['opcode7_operands'],
                effective_attack=attack, runtime_activation_confirmed=False,
                scope='Explicit observed callback component only; no automatic trigger, target count, cap, defense, crit or support chain inferred.')


class ObservedFollowups:
    def __init__(self, revision, roster, effect_resolver=None):
        self.revision = revision
        self.roster = roster
        self.effect_resolver = effect_resolver
        self.receipts = []
        self.causes = set()
        self.child_attacks = set()
        self.forecasts = []
        self.predictions = []
        self.forecast_attempts = set()
        self.reference_seen = {}

    def apply(self, e, turn, hits, allies, key_loadouts=None, buff_snapshot=None, *, predicted=False):
        status = e['event'] == STATUS_EVENT
        peritya = e['event'] == 'peritya_callback_observed'
        if not peritya and not status and e['event'] != 'doll_callback_observed':
            raise ValueError('검토된 콜백 관측 이벤트 필요')
        _shape(e, ('event', 'occurrence', 'unit_id', 'trigger_hit', 'target_id', 'buff_id', 'skill_id', 'effective_attack')
               + (STATUS_FIELDS if status else () if peritya else ('activation_observed',)) + callback_context_fields(e))
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        unit = _int(e['unit_id'], 1, 1000000, '후속 공격 인형 ID')
        target = _int(e['target_id'], 1, 1000000, '외부 적 대상')
        cause = _int(e['trigger_hit'], 1, e['occurrence']-1, '확인된 원인 타격')
        if unit not in self.roster or (peritya and self.roster[unit]['doll_id'] != 1021) or target in self.roster:
            raise ValueError('등록 인형 및 외부 적 대상 필요')
        if unit in allies and allies[unit]['hp']==0:
            raise ValueError('관측된 사망 인형의 후속 공격 미지원')
        origin = hits.get(cause)
        # Narrow explicit observation subset: other ally's damage of the selected
        # type to the same target. Not an inference that such hits trigger a callback.
        if (origin is None or origin['turn']!=turn or origin['hit']['attacker_id']==unit
                or (not status and origin['hit']['attack_type'] != ('area' if peritya else 'single')) or origin['hit']['target_id'] != target):
            raise ValueError('동일 턴 다른 아군의 지정 유형 타격 및 같은 대상의 확인 필요')
        if (unit, cause) in self.causes or (unit, cause) in self.forecast_attempts:
            raise ValueError('동일 원인 콜백 중복 관측 미지원')
        args = dict(revision=self.revision, rank=self.roster[unit]['rank'], buff_id=e['buff_id'],
                    skill_id=e['skill_id'], effective_attack=e['effective_attack'])
        if status:
            if not predicted and any(r['turn']==turn and r['unit_id']==unit for r in self.forecasts):
                raise ValueError('동일 턴 상태 지원 예측 이후 실제 관측 혼합 미지원')
            loadout = (key_loadouts or {}).get(unit, {})
            used = self.status_used(unit, turn)
            result = status_callback_component(revision=self.revision, doll_id=self.roster[unit]['doll_id'],
                rank=self.roster[unit]['rank'], event=e, key_ids=loadout.get('key_ids'), used=used, predicted=predicted)
        elif peritya:
            result = peritya_callback_component(**args)
        else:
            result = observed_single_callback_component(**args, doll_id=self.roster[unit]['doll_id'],
                                                        activation_observed=e['activation_observed'])
        receipt = dict(occurrence=e['occurrence'], turn=turn, unit_id=unit, trigger_hit=cause,
                       target_id=target, **result)
        if 'active_buff_context' in e:
            if buff_snapshot is None:
                raise ValueError('후속 공격 시점 버프 스냅샷 필요')
            receipt.update(self.project_damage(result, e, buff_snapshot))
        elif 'damage_context' in e:
            receipt['modeled_damage'] = observed_attack_damage(result, e['effective_attack'], e['damage_context'])
        self.causes.add((unit, cause))
        if predicted:
            receipt.update(activation_predicted=True, ranking_included=False,
                           scope='Conditional base-status support forecast; actual activation is not observed.')
            self.predictions.append(receipt)
        else:
            self.receipts.append(receipt)
        return dict(receipt)

    def status_used(self, unit, turn):
        return sum(r['turn']==turn and r['unit_id']==unit and 'status' in r
                   for r in (*self.receipts, *self.predictions))

    def forecast_status(self, e, turn, hits, allies, key_loadouts, buff_snapshot=None, *, target_dead=False):
        """Conditional base-rule forecast from a declared status application.

        Caller confirms the status/application, range, other requirements and
        unmodified base cap. No status is inferred from a skill or hit alone.
        Known ineligibility is skipped; unknown loadout/rules fail closed.
        """
        _shape(e, ('event', 'occurrence', 'trigger_hit') + STATUS_FORECAST_FIELDS + callback_context_fields(e))
        if e['event'] != STATUS_FORECAST_EVENT or not turn:
            raise ValueError('확인된 턴과 상태 지원 예측 이벤트 필요')
        unit = _int(e['unit_id'], 1, 1000000, '상태 지원 인형')
        cause = _int(e['trigger_hit'], 1, e['occurrence']-1, '원인 타격')
        target = _int(e['target_id'], 1, 1000000, '대상')
        if unit not in self.roster or target in self.roster or (unit,cause) in self.causes or (unit,cause) in self.forecast_attempts:
            raise ValueError('등록 인형·외부 대상·중복 없는 상태 지원 예측 필요')
        origin = hits.get(cause)
        if (origin is None or origin['turn']!=turn or origin['hit']['attacker_id']==unit
                or origin['hit']['target_id']!=target):
            raise ValueError('동일 턴 다른 아군의 동일 대상 원인 타격 필요')
        member = self.roster[unit]
        ref = status_callback_reference(revision=self.revision, doll_id=member['doll_id'], rank=member['rank'])
        if ref is None or e['status']!=ref['status']:
            raise ValueError('현재 인형의 검토된 상태 지원 규칙 필요')
        if (type(e['status_applied']) is not bool or type(e['in_range']) is not bool
                or e['confirmed_base_limit'] is not True or e['confirmed_other_conditions'] is not True):
            raise ValueError('상태 부여·사거리·기본 한도·기타 조건 명시 확인 필요')
        key_ids = key_loadouts.get(unit, {}).get('key_ids')
        if key_ids is None or ref['excluded_expansion_key'] in key_ids:
            raise ValueError('확인된 기본 장착 키 조건 필요')
        attack = _number(e['effective_attack'], '예측 공격력')
        if attack < 0:
            raise ValueError('공격력 범위 오류')
        if 'damage_context' in e:
            # Validate even on skipped branches, so invalid templates cannot
            # become silently acceptable depending on order.
            observed_attack_damage(ref, attack, e['damage_context'])
        used = self.status_used(unit, turn)
        reason = None
        if target_dead:
            reason = 'target_dead'
        elif unit in allies and allies[unit]['hp']==0:
            reason = 'owner_dead'
        elif ref['required_key'] is not None and ref['required_key'] not in key_ids:
            reason = 'required_key_absent'
        elif not e['status_applied']:
            reason = 'status_not_applied'
        elif not e['in_range']:
            reason = 'out_of_range'
        elif used >= ref['base_turn_cap']:
            reason = 'base_cap_reached'
        report = dict(occurrence=e['occurrence'], turn=turn, unit_id=unit, target_id=target,
                      trigger_hit=cause, status=e['status'], skill_id=ref['skill_id'],
                      buff_id=ref['buff_id'], used_before=used, base_turn_cap=ref['base_turn_cap'],
                      activation_observed=False, activation_predicted=reason is None,
                      runtime_activation_confirmed=False, skipped=reason)
        if reason is None:
            internal = {k:v for k,v in e.items() if k!='confirmed_other_conditions'}
            internal.update(event=STATUS_EVENT, buff_id=ref['buff_id'], skill_id=ref['skill_id'], activation_observed=False)
            receipt = self.apply(internal, turn, hits, allies, key_loadouts, buff_snapshot, predicted=True)
            report['used_after'] = receipt['used_this_turn']
        else:
            report['used_after'] = used
        self.forecast_attempts.add((unit,cause))
        self.forecasts.append(report)
        return dict(report)

    def apply_typed(self, e, turn, allies, buff_snapshot=None):
        """Replay explicit occurrence with no assumed allied-hit causality."""
        _shape(e, ('event', 'occurrence') + TYPED_FIELDS + callback_context_fields(e))
        if e['event'] != TYPED_EVENT or not turn:
            raise ValueError('확인된 턴과 유형 콜백 관측 필요')
        unit = _int(e['unit_id'], 1, 1000000, '콜백 인형 ID')
        target = _int(e['target_id'], 1, 1000000, '외부 적 대상')
        if unit not in self.roster or target in self.roster:
            raise ValueError('등록 인형 및 외부 적 대상 필요')
        if unit in allies and allies[unit]['hp'] == 0:
            raise ValueError('관측된 사망 인형의 후속 공격 미지원')
        if 'damage_context' in e and e['damage_context'] is None:
            raise ValueError('피해 계산 조건 필요')
        result = observed_typed_callback_component(revision=self.revision, doll_id=self.roster[unit]['doll_id'],
            rank=self.roster[unit]['rank'], buff_id=e['buff_id'], skill_id=e['skill_id'],
            effective_attack=e['effective_attack'], activation_observed=e['activation_observed'],
            damage_context=None if 'active_buff_context' in e else e.get('damage_context'))
        receipt = dict(occurrence=e['occurrence'], turn=turn, unit_id=unit, trigger_hit=None,
                       target_id=target, typed_callback=True, **result)
        if 'active_buff_context' in e:
            if buff_snapshot is None:
                raise ValueError('후속 공격 시점 버프 스냅샷 필요')
            receipt.update(self.project_damage(result, e, buff_snapshot))
        self.receipts.append(receipt)
        return dict(receipt)

    def apply_extra(self, e, turn, allies):
        _shape(e, ('event','occurrence') + extra_attack_fields(e))
        unit = _int(e['unit_id'],1,1000000,'추가 공격 인형')
        target = _int(e['target_id'],1,1000000,'외부 적 대상')
        if (e['event']!=EXTRA_ATTACK_EVENT or not turn or unit not in self.roster or target in self.roster
                or (unit in allies and allies[unit]['hp']==0)):
            raise ValueError('확인된 턴과 생존 인형 및 외부 적 대상 필요')
        member=self.roster[unit]
        result=observed_extra_attack(member['doll_id'],member['rank'],e)
        receipt=dict(occurrence=e['occurrence'],turn=turn,unit_id=unit,target_id=target,trigger_hit=None,**result)
        self.receipts.append(receipt)
        return dict(receipt)

    def apply_child(self, e, turn, allies, resources):
        """A field3 child attack is not a buff callback or automatic activation."""
        from .registry import BY_DOLL
        _shape(e, ('event','occurrence','unit_id','cast_occurrence') + CHILD_ATTACK_FIELDS
               + (('damage_context',) if 'damage_context' in e else ())
               + (('formula_observation',) if 'formula_observation' in e else ()))
        unit = _int(e['unit_id'],1,1000000,'시전 인형')
        target = _int(e['target_id'],1,1000000,'외부 적 대상')
        cast_id = _int(e['cast_occurrence'],1,e['occurrence']-1,'후속 공격 원인 시전')
        cast = resources.casts.get(cast_id)
        if (not turn or not cast or cast['unit_id']!=unit or cast['turn']!=turn or resources.latest_cast.get(unit)!=cast_id
                or 'replacement' in cast or target in self.roster or e['activation_observed'] is not True
                or (unit in allies and allies[unit]['hp']==0)):
            raise ValueError('동일 턴의 직전 기본 시전 및 후속 공격 관측 필요')
        member = self.roster[unit]
        sid = cast['skill_id']
        rule = getattr(BY_DOLL[member['doll_id']], 'CHILD_ATTACK_CASTS', {}).get(sid)
        selection = (_int(e['edge_index'],0,1024,'후속 참조 번호'), _int(e['skill_id'],1,10**12,'후속 스킬'),
                     _int(e['attack_command_index'],0,1024,'피해 명령 번호'))
        formula = getattr(BY_DOLL[member['doll_id']], 'CHILD_FORMULA_ATTACK_CASTS', {}).get(sid)
        formula_receipt = None
        if formula is not None:
            edge, skill, command, fid, base, terms, stab_index, stab = formula
            observation = e.get('formula_observation')
            _shape(observation, ('formula_id','inputs','confirmed_inputs'))
            if (formula[:3]!=selection or type(observation['formula_id']) is not int or observation['formula_id']!=fid
                    or observation['confirmed_inputs'] is not True):
                raise ValueError('정확한 수식 참조 및 입력 관측 필요')
            inputs = observation['inputs']
            _shape(inputs, tuple(ref for ref,_ in terms))
            values = {ref:_int(inputs[ref],0,1000000,'원시 수식 입력') for ref,_ in terms}
            raw = base + sum(values[ref]*weight for ref,weight in terms)
            formula_receipt = dict(formula_id=fid,inputs=values,base_raw_pow=base,input_weights=dict(terms),
                                   input_semantics_confirmed=False,automatic_input_inference=False)
        else:
            if rule is None or rule[:3]!=selection or 'formula_observation' in e:
                raise ValueError('검토된 후속 피해 명령 불일치')
            edge, skill, command, raw, stab_index, stab = rule
        graph = inspect_doll_skill_graph(revision=self.revision,doll_id=member['doll_id'],rank=member['rank'],root_type='rank_skill',root_id=sid)
        nodes = {n['reference_id']:n for n in graph['nodes'] if n['record_type']=='skill'}
        child = nodes.get(skill)
        if (not child or not any(r['field']==3 and r['index']==edge and r['target_type']=='skill' and r['target_id']==skill
                                 for r in nodes[sid]['edges'])
                or child['literal_pow_arguments']!=([] if formula_receipt is not None else [dict(command_index=command,raw_value=raw)])
                or child['command_opcodes'].count(1)!=1
                or child['opcode2_operands']!=[dict(command_index=stab_index,raw_value=stab)]):
            raise ValueError('후속 피해 원본 참조 불일치')
        key = (cast_id,edge,command,target)
        if key in self.child_attacks:
            raise ValueError('동일 시전 후속 명령 대상 중복 관측')
        attack = _number(e['effective_attack'],'관측 유효 공격력')
        if attack<0:
            raise ValueError('유효 공격력 범위 오류')
        with localcontext() as ctx:
            ctx.prec = 256
            nominal = attack*Decimal(raw)/1000
        receipt = dict(occurrence=e['occurrence'],turn=turn,unit_id=unit,target_id=target,skill_id=skill,
                       trigger_hit=None,raw_pow=raw,attack_command_index=command,effective_attack=attack,
                       nominal_attack_component=nominal,stability_arguments=child['opcode2_operands'],
                       cast_child_reference=dict(cast_occurrence=cast_id,parent_skill_id=sid,edge_index=edge),
                       runtime_activation_confirmed=False,scope='Explicit field3 child attack; no automatic activation, repeat, target selection or ranking inclusion.')
        if formula_receipt is not None:
            receipt['formula_observation'] = formula_receipt
        if 'damage_context' in e:
            receipt['modeled_damage'] = observed_attack_damage(receipt,attack,e['damage_context'])
        self.child_attacks.add(key)
        self.receipts.append(receipt)
        return dict(receipt)

    def apply_command(self, e, turn, allies, resources):
        """Explicit parent/child command, with raw affine inputs; not a full skill."""
        from .registry import BY_DOLL
        from .skill_graph_catalog import GRAPH_NODES, SKILL_OPCODE2_OPERANDS
        _shape(e, ('event','occurrence','unit_id','cast_occurrence') + CHILD_ATTACK_FIELDS
               + (('damage_context',) if 'damage_context' in e else ())
               + (('formula_observation',) if 'formula_observation' in e else ()))
        unit = _int(e['unit_id'],1,1000000,'시전 인형')
        target = _int(e['target_id'],1,1000000,'외부 적 대상')
        cast_id = _int(e['cast_occurrence'],1,e['occurrence']-1,'원인 시전')
        cast = resources.casts.get(cast_id)
        if (not turn or not cast or cast['unit_id']!=unit or cast['turn']!=turn or resources.latest_cast.get(unit)!=cast_id
                or 'replacement' in cast or target in self.roster or e['activation_observed'] is not True
                or (unit in allies and allies[unit]['hp']==0)):
            raise ValueError('동일 턴 직전 기본 시전 및 실제 명령 발동 관측 필요')
        member = self.roster[unit]
        sid = cast['skill_id']
        edge = None if e['edge_index'] is None else _int(e['edge_index'],0,1024,'후속 참조 번호')
        source = _int(e['skill_id'],1,10**12,'원본 스킬')
        command = _int(e['attack_command_index'],0,1024,'피해 명령 번호')
        rule = next((r for r in getattr(BY_DOLL[member['doll_id']], 'CAST_ATTACK_COMPONENTS', {}).get(sid,())
                     if r[:3]==(edge,source,command)),None)
        if rule is None:
            raise ValueError('검토된 시전 명령 참조 필요')
        _,_,_,raw_rule,stab_index,stab_rule = rule
        node = GRAPH_NODES['skill',source]
        if ((edge is None and source!=sid) or (edge is not None and not any(
                f==3 and j==edge and k=='skill' and ref==source for f,j,k,ref,tag in GRAPH_NODES['skill',sid][0]))
                or node[2][command]!=1 or (isinstance(raw_rule,int) and (command,raw_rule) not in node[3])
                or (stab_index is not None and node[2][stab_index]!=2)
                or (isinstance(stab_rule,int) and (stab_index,stab_rule) not in SKILL_OPCODE2_OPERANDS.get(source,()))):
            raise ValueError('원본 시전 명령 참조 불일치')
        formulas = {str(r[0]):r for r in (raw_rule,stab_rule) if isinstance(r,tuple)}
        values = {}
        if formulas:
            obs = e.get('formula_observation')
            _shape(obs,('inputs','confirmed_inputs'))
            _shape(obs['inputs'],tuple(formulas))
            if obs['confirmed_inputs'] is not True:
                raise ValueError('원시 수식 입력 확인 필요')
            for fid,(_,base,terms) in formulas.items():
                inputs = obs['inputs'][fid]
                _shape(inputs,tuple(ref for ref,_ in terms))
                values[fid] = {ref:_int(inputs[ref],0,1000000,'원시 수식 입력') for ref,_ in terms}
        elif 'formula_observation' in e:
            raise ValueError('고정 명령 수식 입력 금지')
        def resolve(rule):
            if not isinstance(rule,tuple):
                return rule
            fid,base,terms=rule
            return base+sum(values[str(fid)][ref]*weight for ref,weight in terms)
        raw,stab = resolve(raw_rule),resolve(stab_rule)
        key=(cast_id,edge,command,target)
        if key in self.child_attacks:
            raise ValueError('동일 시전 명령 대상 중복 관측')
        attack = _number(e['effective_attack'],'관측 유효 공격력')
        if attack<0:
            raise ValueError('유효 공격력 범위 오류')
        with localcontext() as ctx:
            ctx.prec=256
            nominal=attack*Decimal(raw)/1000
        receipt=dict(occurrence=e['occurrence'],turn=turn,unit_id=unit,target_id=target,skill_id=source,
                     trigger_hit=None,raw_pow=raw,attack_command_index=command,effective_attack=attack,
                     nominal_attack_component=nominal,stability_arguments=[] if stab_index is None else [dict(command_index=stab_index,raw_value=stab)],
                     cast_command_reference=dict(cast_occurrence=cast_id,parent_skill_id=sid,edge_index=edge),
                     runtime_activation_confirmed=False,scope='Observed source command only; no automatic hit, target, formula input, stability loss or ranking inclusion.')
        if formulas:
            receipt['formula_observation']=dict(inputs=values,raw_pow=raw,raw_stability=stab,input_semantics_confirmed=False,automatic_input_inference=False)
        if 'damage_context' in e:
            # The Sabrina auxiliary command has a different raw damage flag; keep nominal only.
            if source==102907012:
                raise ValueError('보조 피해 명령은 명목 성분만 검토됨')
            receipt['modeled_damage']=observed_attack_damage(receipt,attack,e['damage_context'])
        self.child_attacks.add(key)
        self.receipts.append(receipt)
        return dict(receipt)

    def project_damage(self, result, event, snapshot):
        from .callback_effects import FIELD
        effects = None
        if FIELD in event:
            if self.effect_resolver is None:
                raise ValueError('후속 공격의 장비·키 스냅샷 필요')
            effects = self.effect_resolver(event)
        return project_callback_damage(result, event, snapshot, effects, reference_seen=self.reference_seen)

    def result(self):
        with localcontext() as ctx:
            ctx.prec = 256
            total = sum((r['nominal_attack_component'] for r in self.receipts), Decimal(0))
        return dict(observed_callback_attacks=self.receipts, callback_nominal_attack_total=total,
                    status_callback_forecasts=self.forecasts, predicted_status_callback_attacks=self.predictions)
