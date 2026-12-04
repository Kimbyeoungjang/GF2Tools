"""Static mirage references and explicit paired-stat comparisons, never spawn inference."""
from fractions import Fraction
from .mirage_catalog import MIRAGE_MODELS, MIRAGE_COMMANDS
from .registry import BY_DOLL
from .receipts import _int, _shape
from ..combat_key_effects import REVISION
from ..combat_formula_research import _number


def model_reference(model_id):
    if type(model_id) is not int or model_id not in MIRAGE_MODELS:
        raise ValueError('검토된 분신 모델 ID 필요')
    pairs, props, field9, field10, skills, field2 = MIRAGE_MODELS[model_id]
    return dict(model_id=model_id, replacements=[dict(source_skill_id=a, replacement_skill_id=b) for a,b in pairs],
                field8_properties=list(props), field9_values=list(field9), field10_values=list(field10),
                field21_skill_ids=list(skills), field2_references=list(field2),
                literal_spawn_commands=[dict(skill_id=sid, command_index=idx) for sid,idx,v,formula in MIRAGE_COMMANDS if not formula and v==model_id],
                inheritance_confirmed=False, activation_confirmed=False)


def rank_mirage_references(doll_id, rank):
    _int(rank,0,6,'돌파')
    if type(doll_id) is not int or doll_id not in BY_DOLL:
        raise ValueError('인형 ID 불일치')
    if doll_id == 1058:
        return [dict(model_reference(581+rank), selector_id=581+rank, source_formula_id=10580401)]
    module = BY_DOLL[doll_id]
    refs = getattr(module,'MIRAGE_RANK_REFERENCES',None)
    if refs is None:
        return []
    out = []
    for mid, commands in refs[rank]:
        out.append(dict(model_reference(mid), rank_reference_command_ids=list(commands), rank_reference_only=True))
    return out


def compare_mirage_stats(*, revision, doll_id, rank, model_id, frame_id, source_unit_id, mirage_unit_id, observations, confirmed):
    """Compare same-frame source and mirage values; raw field9/10 are NOT interpreted."""
    if revision != REVISION or confirmed is not True:
        raise ValueError('원본 리비전 및 관측 확인 필요')
    _int(frame_id,1,10**12,'동일 관측 프레임')
    _int(source_unit_id,1,10**12,'원본 유닛 ID')
    _int(mirage_unit_id,1,10**12,'분신 유닛 ID')
    if source_unit_id == mirage_unit_id:
        raise ValueError('원본 및 분신 유닛 구분 필요')
    refs = rank_mirage_references(doll_id,rank)
    ref = next((r for r in refs if type(model_id) is int and r['model_id']==model_id),None)
    if ref is None or type(observations) is not list or not 1 <= len(observations) <= 3:
        raise ValueError('돌파 분신 참조 및 관측 목록 불일치')
    rows = []
    seen = set()
    for item in observations:
        _shape(item,('property','source_value','mirage_value'))
        prop = item['property']
        if type(prop) is not str or prop not in ('pow','max_hp','shield_armor') or prop in seen:
            raise ValueError('중복 또는 미지원 능력치')
        seen.add(prop)
        source = Fraction(_number(item['source_value'],'원본 유닛 능력치'))
        mirage = Fraction(_number(item['mirage_value'],'분신 능력치'))
        if source < 0 or mirage < 0:
            raise ValueError('음수 능력치 금지')
        index = ref['field8_properties'].index(prop) if prop in ref['field8_properties'] else None
        raw9 = ref['field9_values'][index] if index is not None and ref['field9_values'] else None
        raw10 = ref['field10_values'][index] if index is not None and ref['field10_values'] else None
        rows.append(dict(property=prop, source_value=str(source), mirage_value=str(mirage),
                         exact_ratio=str(mirage/source) if source else None, raw_field9=raw9, raw_field10=raw10,
                         inheritance_confirmed=False))
    return dict(revision=revision,doll_id=doll_id,rank=rank,model_id=model_id,frame_id=frame_id, comparisons=rows,
                source_unit_id=source_unit_id, mirage_unit_id=mirage_unit_id, source_unit_role='caller_observed', activation_confirmed=False, damage_scoring=False)


def mirage_catalog(*, revision):
    if revision != REVISION:
        raise ValueError('원본 리비전 불일치')
    return dict(revision=revision, models=[model_reference(mid) for mid in sorted(MIRAGE_MODELS)],
                formula_spawn_commands=[dict(skill_id=sid,command_index=idx,formula_id=v) for sid,idx,v,formula in MIRAGE_COMMANDS if formula],
                unassigned_model_ids=sorted(set(MIRAGE_MODELS)-{*range(581,588),10770501,10770502,10840801,10840802,10840803}),
                activation_confirmed=False, inheritance_confirmed=False)
