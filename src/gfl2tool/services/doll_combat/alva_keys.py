"""Explicit Alva key projections. No runtime buff activation or stacking claim."""
from decimal import Decimal, localcontext
from .receipts import _shape, _int, _bool
from .alva_attacks import _models
from ..combat_scenarios import _panel
from ..combat_formula_research import _number

FIELD = 'alva_attack_key_projection'


def project_attack(event, proof, cycle):
    counter = event['event']=='alva_counter'
    _shape(proof, ('buff_id','stacks','confirmed_pre_effect_inputs','already_applied_buff_ids') + (('base_attack',) if counter else ()))
    stacks = _int(proof['stacks'],0,6,'공격력 스택')
    active = proof['already_applied_buff_ids']
    if (206504 not in cycle.keys or cycle.attack_stacks is None or stacks!=cycle.attack_stacks
            or _int(proof['buff_id'],1,10**10,'공격력 버프')!=106509041
            or not _bool(proof['confirmed_pre_effect_inputs']) or not isinstance(active,list) or len(active)>256
            or any(type(v) is not int or not 1 <= v <= 10**10 for v in active) or len(set(active))!=len(active)
            or set(active)&{10650904,106509041}):
        raise ValueError('고유키 공격력 스택 및 중복 없는 공격 입력 필요')
    if event['event'] not in ('alva_direct_attack','alva_echo','alva_ultimate','alva_counter'):
        raise ValueError('일반·액티브·메아리·단일 결전기·반격만 공격력 키 투영 지원')
    receipt = event['receipt']
    if not isinstance(receipt,dict):
        raise ValueError('공격 관측 필요')
    if counter:
        # The effective attack can already contain unrelated buffs. Add the key
        # contribution against the explicitly observed pre-battle panel instead.
        base = _number(proof['base_attack'],'기초 공격력')
        effective = _number(receipt.get('effective_attack'),'키 적용 전 유효 공격력')
        if base <= 0 or effective < 0 or not isinstance(receipt.get('damage_context'),dict):
            raise ValueError('반격 기초 공격력 및 키 적용 전 피해 입력 필요')
        with localcontext() as ctx:
            ctx.prec = 256
            revised = dict(receipt,effective_attack=effective+base*Decimal(stacks*3)/100)
        return dict(event,receipt=revised), stacks
    def boost(hit):
        if not isinstance(hit,dict) or not isinstance(hit.get('effects'),dict):
            raise ValueError('공격 효과 관측 필요')
        with localcontext() as ctx:
            ctx.prec = 256
            effects = dict(hit['effects'],attack_buff_percent=_number(hit['effects'].get('attack_buff_percent'),'공격력 증가')+Decimal(stacks*3))
        return dict(hit,effects=effects)
    if event['event']=='alva_echo':
        if not isinstance(receipt.get('hits'),list):
            raise ValueError('대상별 공격 관측 필요')
        revised = dict(receipt,hits=[boost(h) for h in receipt['hits']])
    else:
        revised = boost(receipt)
    return dict(event,receipt=revised), stacks


def preserve_baseline(result, original, stacks, echo=False):
    panel = _panel(original['panel'])
    def attach(hit, source):
        coeffs = [(label,m['coefficient_permille'],m['nominal_stability_damage']) for label,m in hit['models'].items()]
        baseline = _models(panel,source,coeffs,hit['damage_observation'])
        hit[FIELD] = dict(stacks=stacks,nominal_attack_bonus_permille=stacks*30,
                          baseline_models=baseline,stacking_confirmed=False,automatic_activation=False)
    if echo:
        for item,source in zip(result['hits'],original['hits']):
            attach(item['attack'],source)
    else:
        attach(result,original)


def leap_ally(proof, alva, cycle):
    _shape(proof, ('command_buff_id','active_observed'))
    stack = alva['shield_stack_proof']
    if (921065 not in cycle.keys or not stack or stack['key_count']!=1 or not stack['instances']
            or _int(proof['command_buff_id'],1,10**10,'방어 무시 명령')!=1065080827
            or not _bool(proof['active_observed'])):
        raise ValueError('도약키 및 활성 혹한 보호막의 빙결 방어 무시 관측 필요')
    return dict(command_buff_id=1065080827,defense_ignore_permille=150,combination_model='sequential_remaining_defense',stacking_confirmed=False)


def validate_shield_key(event, cycle):
    if cycle.stacks is None or 921065 in cycle.keys:
        return
    kind = event['event']
    conversions = []
    if kind=='alva_shield_conversion':
        conversions = [event]
    elif kind=='alva_ultimate' and isinstance(event.get('receipt'),dict):
        conversions = event['receipt'].get('conversions')
    elif kind=='alva_ultimate_multi':
        conversions = list(event.get('aggregate_conversions') or []) if isinstance(event.get('aggregate_conversions'),list) else []
        if isinstance(event.get('hits'),list):
            for hit in event['hits']:
                if isinstance(hit,dict) and isinstance(hit.get('conversions'),list):
                    conversions.extend(hit['conversions'])
    if not isinstance(conversions,list):
        return
    for conversion in conversions:
        proof = conversion.get('enhancement_observation') if isinstance(conversion,dict) else None
        if isinstance(proof,dict) and isinstance(proof.get('command_buff_ids'),list) and 106509083 in proof['command_buff_ids']:
            raise ValueError('도약키 미장착 보호막 강화 명령 불가')
