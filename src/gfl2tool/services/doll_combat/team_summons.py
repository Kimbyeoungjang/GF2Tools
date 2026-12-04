"""Explicit summon lifecycle observations; nominal components never enter damage scores."""
from decimal import Decimal, localcontext

from .receipts import _int, _shape
from .sentinel_lainie import PERSONA_MODEL, PERSONA_CASTS, PERSONA_ATTACK_PAIRS, NAMED_RECORD_RESET, observed_compound_component
from .skill_graph_catalog import GRAPH_NODES
from .followup_state import state_fields
from .observed_attack_damage import observed_attack_damage
from .summon_sources import resolve_summon_source, resolve_formula_summon, observed_summon_component, observed_summon_basis_component, summon_attack_fields

SUMMON_EVENTS = frozenset(('summon_spawn_observed', 'summon_attack_observed', 'summon_remove_observed'))
SOURCE_FIELDS = ('root_type', 'root_id', 'source_type', 'source_id', 'summon_command_index', 'summon_model_id')


def spawn_binding_fields(event, *, template=False):
    if 'cast_binding' not in event:
        if 'model_formula_observation' in event:
            raise ValueError('수식형 소환의 시전 연결 필요')
        return ()
    binding = event['cast_binding']
    _shape(binding, ('edge_index','activation_observed') + (() if template else ('cast_occurrence',)))
    if binding['activation_observed'] is not True:
        raise ValueError('소환 발동 명시 관측 필요')
    if binding['edge_index'] is not None:
        _int(binding['edge_index'],0,1024,'후속 소환 참조 번호')
    if 'model_formula_observation' in event:
        if binding['edge_index'] is not None:
            raise ValueError('수식형 소환은 직접 시전 관측만 지원')
        return ('cast_binding','model_formula_observation')
    return ('cast_binding',)


def validate_spawn_cast(event, turn, resources):
    if 'cast_binding' not in event:
        return None
    binding = event['cast_binding']
    cast_id = _int(binding['cast_occurrence'],1,event['occurrence']-1,'소환 원인 시전')
    unit = event['unit_id']
    cast = resources.casts.get(cast_id)
    if (not cast or cast['unit_id']!=unit or cast['turn']!=turn or resources.latest_cast.get(unit)!=cast_id
            or 'replacement' in cast or event['root_type']!='rank_skill' or event['root_id']!=cast['skill_id']
            or event['source_type']!='skill'):
        raise ValueError('동일 턴의 실제 직전 기본 시전 소환 필요')
    sid, source, edge = cast['skill_id'], event['source_id'], binding['edge_index']
    if edge is None:
        if source!=sid:
            raise ValueError('직접 소환 원본 스킬 불일치')
    elif source==sid or not any(f==3 and j==edge and k=='skill' and target==source
                                for f,j,k,target,tag in GRAPH_NODES.get(('skill',sid),((),))[0]):
        raise ValueError('정확한 1단계 후속 소환 참조 필요')
    return dict(cast_occurrence=cast_id, edge_index=edge, activation_observed=True,
                automatic_activation_confirmed=False)


class TeamSummons:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.instances = {}
        self.attacks = []
        self.targets = set()

    def apply(self, e, turn, allies, resources, *, lainie=None, previous=None):
        if not turn:
            raise ValueError('확인된 턴 시작 필요')
        common = ('event', 'occurrence', 'unit_id', 'summon_instance_id')
        kind = e['event']
        extra = {'summon_spawn_observed': SOURCE_FIELDS,
                 'summon_attack_observed': ('target_id', 'skill_id', 'attack_command_index'),
                 'summon_remove_observed': ()}
        _shape(e, common + extra[kind] + (summon_attack_fields(e) if kind == 'summon_attack_observed' else ())
               + (state_fields(e, summon=True) if kind == 'summon_attack_observed' else ())
               + (spawn_binding_fields(e) if kind == 'summon_spawn_observed' else ()))
        unit = _int(e['unit_id'], 1, 1000000, '소환자')
        instance = _int(e['summon_instance_id'], 1, 1000000, '로컬 소환물 인스턴스')
        if unit not in self.roster:
            raise ValueError('등록된 소환자 필요')
        member = self.roster[unit]
        identity = dict(revision=self.revision, doll_id=member['doll_id'], rank=member['rank'])
        if kind == 'summon_spawn_observed':
            if instance in self.instances or instance in self.roster or instance in self.targets:
                raise ValueError('소환물 인스턴스 ID 중복 또는 아군 ID 충돌')
            if unit in allies and allies[unit]['hp'] == 0:
                raise ValueError('관측된 사망 인형의 신규 소환 미지원')
            source = {k: e[k] for k in SOURCE_FIELDS}
            if source['root_type'] == 'reviewed_passive_spawn':
                if (turn != 1 or 'cast_binding' in e or any(
                    r['unit_id'] == unit and r['source']['root_type'] == 'reviewed_passive_spawn'
                    for r in self.instances.values())):
                    raise ValueError('전투 시작 페가수스 소환은 첫 턴에 소환자별 1회 관측만 지원')
            formula_receipt = None
            persona = source['root_type'] == 'reviewed_persona_spawn'
            if persona:
                if (member['doll_id'] != 1058 or source != dict(root_type='reviewed_persona_spawn',
                        root_id=PERSONA_CASTS[member['rank']], source_type='skill', source_id=PERSONA_CASTS[member['rank']],
                        summon_command_index=0, summon_model_id=PERSONA_MODEL)
                        or any(type(source[k]) is not int for k in ('root_id','source_id','summon_command_index','summon_model_id'))
                        or 'cast_binding' in e or 'model_formula_observation' in e
                        or not previous or previous['event'] != 'lainie_summon' or previous['unit_id'] != unit
                        or not (lainie or {}).get(unit, {}).get('summon_present')
                        or any(r['unit_id']==unit and r['active'] and r['source']['root_type']=='reviewed_persona_spawn'
                               for r in self.instances.values())):
                    raise ValueError('직전 레이니 소환 및 정확한 페르소나 모델 관측 필요')
            elif 'model_formula_observation' in e:
                formula_receipt = resolve_formula_summon(**identity, **source, model_formula_observation=e['model_formula_observation'])
            else:
                resolve_summon_source(**identity, **source)
            binding = validate_spawn_cast(e,turn,resources)
            self.instances[instance] = dict(unit_id=unit, source=source, active=True,
                                            spawn_occurrence=e['occurrence'], spawn_turn=turn,
                                            remove_occurrence=None, attack_count=0)
            result = dict(unit_id=unit, summon_instance_id=instance, summon_model_id=source['summon_model_id'], active=True)
            if persona:
                result['persona_spawn_occurrence'] = previous['occurrence']
                self.instances[instance]['persona_spawn_occurrence'] = previous['occurrence']
            if binding is not None:
                self.instances[instance]['cast_binding'] = binding
                result['cast_binding'] = dict(binding)
            if formula_receipt is not None:
                self.instances[instance]['model_formula_observation'] = formula_receipt
                result['model_formula_observation'] = dict(formula_receipt)
            return result
        row = self.instances.get(instance)
        if row is None or not row['active'] or row['unit_id'] != unit:
            raise ValueError('동일 소환자의 활성 소환물 관측 필요')
        persona = row['source']['root_type'] == 'reviewed_persona_spawn'
        if kind == 'summon_remove_observed':
            if persona:
                raise ValueError('페르소나 제거는 레이니 자원 원장으로 관측 필요')
            row['active'] = False
            row['remove_occurrence'] = e['occurrence']
            return dict(unit_id=unit, summon_instance_id=instance, active=False)
        if 'model_formula_observation' in row:
            raise ValueError('수식형 소환 모델의 검토된 직접 공격 참조 없음')
        target = _int(e['target_id'], 1, 1000000, '외부 공격 대상')
        if target in self.roster or target in self.instances:
            raise ValueError('등록 아군 또는 소환물 공격 미지원')
        # Explicit observation does not infer the summon disappears with its owner.
        args = dict(**identity, **row['source'], skill_id=e['skill_id'], attack_command_index=e['attack_command_index'])
        receipt = dict(occurrence=e['occurrence'], turn=turn, unit_id=unit,
                       summon_instance_id=instance, target_id=target)
        if persona:
            if ('persona_observation' not in e or type(e['skill_id']) is not int or e['skill_id'] not in (*PERSONA_ATTACK_PAIRS[member['rank']].values(), NAMED_RECORD_RESET[0])
                    or type(e['attack_command_index']) is not int or e['attack_command_index'] != 0
                    or not (lainie or {}).get(unit, {}).get('summon_present')
                    or any(k in e for k in state_fields(e, summon=True))):
                raise ValueError('활성 페르소나 공격의 명시 원시 수식 관측 필요')
            receipt['skill_id'] = e['skill_id']
            receipt['persona_component'] = observed_compound_component(self.revision, member['rank'], e['skill_id'],
                                                     e['persona_observation'], persona=True)
        elif 'persona_observation' in e:
            raise ValueError('페르소나 전용 관측')
        elif 'basis_observation' in e:
            receipt.update(observed_summon_basis_component(**args, basis_observation=e['basis_observation']))
        else:
            result = observed_summon_component(**args, summon_attack=e['summon_attack'])
            receipt.update(observed_summon_attack=Decimal(str(e['summon_attack'])), **result)
            if 'damage_context' in e:
                receipt['modeled_damage'] = observed_attack_damage(result, e['summon_attack'], e['damage_context'])
        self.targets.add(target)
        row['attack_count'] += 1
        self.attacks.append(receipt)
        return dict(receipt)

    def sync_persona(self, unit, occurrence, present):
        """Follow the already validated upkeep/removal receipt, not inferred lifespan."""
        if not present:
            for row in self.instances.values():
                if row['unit_id'] == unit and row['active'] and row['source']['root_type'] == 'reviewed_persona_spawn':
                    row['active'] = False
                    row['remove_occurrence'] = occurrence

    def result(self):
        with localcontext() as ctx:
            ctx.prec = 256
            total = sum((r['nominal_attack_component'] for r in self.attacks if 'nominal_attack_component' in r), Decimal(0))
        return dict(observed_summon_states=self.instances, observed_summon_attacks=self.attacks,
                    summon_nominal_attack_total=total,
                    summon_basis_component_receipts=[r for r in self.attacks if "nominal_basis_component" in r])
