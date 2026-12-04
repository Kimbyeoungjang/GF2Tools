"""Frame-scoped, explicitly selected reference bindings for reviewed formulas.

Not a decoder of global token prefixes. No missing-buff default, no live reads,
no automatic activation, no damage scoring. All values are caller observations.
"""
from .raw_formula_operands import ATTRIBUTE_FORMULAS, COMPOUND_FORMULAS, FORMULAS, SHIELD_FORMULAS, calculate_formula_operands
from .receipts import _int, _shape
from ..combat_formula_research import _number

_ROLES = ('source', 'recipient', 'actor', 'target', 'owner', 'holder')
# Basis meanings are reviewed per formula, never inferred from a prefix alone.
_BASIS = {
    107208011: {'1:pow,0': 'initial_attack'},
    103907012: {'1:shield_armor,0': 'base_defense'},
    1083080311: {'1:pow,0': 'initial_attack'},
    10800811: {'1:pow,0': 'initial_attack'},
    108008018: {'1:behit_damage,1': 'current_raw_behit_damage_permille'},
}
# Only display-supported context constraints; still not runtime token decoding.
_ROLES_REVIEWED = {
    107208011: {'1:pow,0': 'actor'},
    103907012: {'1:shield_armor,0': 'source', '3:1:103907012': 'recipient'},
    1083080311: {'1:pow,0': 'recipient'},
    10800811: {'1:pow,0': 'source'},
    108008018: {'1:behit_damage,1': 'source'},
}

# New bases remain explicitly observed. Raw critical damage is not a probability.
_BASIS.update({fid: {spec[2]: spec[4]} for fid,spec in ATTRIBUTE_FORMULAS.items()})
_BASIS.update({fid: {'2:shield_hp_type3,1':'current_special_shield'} for fid in SHIELD_FORMULAS})
_ROLES_REVIEWED.update({fid: {spec[2]: spec[5]} for fid,spec in ATTRIBUTE_FORMULAS.items()})

_BASIS.update({fid:dict(zip(spec[2],spec[5])) for fid,spec in COMPOUND_FORMULAS.items()})
_ROLES_REVIEWED.update({fid:dict(zip(spec[2],spec[6])) for fid,spec in COMPOUND_FORMULAS.items()})


def calculate_formula_context(*, revision, doll_id, rank, formula_id, snapshot, bindings, confirmed):
    """Resolve a reviewed formula from an explicit observation frame and roles.

    Display-reviewed roles may be omitted; other roles must be selected by
    the caller. A conservative same-field prefix constraint disallows mixing
    different units within one formula. Cross-formula prefix equivalence is not
    assumed. Zero counts must be explicitly observed, not inferred from absence.
    """
    if confirmed is not True or type(formula_id) is not int or formula_id not in FORMULAS:
        raise ValueError('검토된 수식 및 관측 확인 필요')
    spec = ATTRIBUTE_FORMULAS.get(formula_id)
    if spec is not None and spec[-1] is not None and rank not in spec[-1]:
        raise ValueError('검토된 관측 돌파 범위 불일치')
    compound = COMPOUND_FORMULAS.get(formula_id)
    if compound is not None and compound[8] is not None and rank not in compound[8]:
        raise ValueError('검토된 관측 돌파 범위 불일치')
    _shape(snapshot, ('frame_id', 'roles', 'units'))
    frame = _int(snapshot['frame_id'], 1, 10**12, '관측 프레임')
    roles = snapshot['roles']
    if type(roles) is not dict or not roles or set(roles)-set(_ROLES):
        raise ValueError('관측 역할 오류')
    for uid in roles.values():
        _int(uid, 1, 10**12, '관측 유닛')
    units = snapshot['units']
    if type(units) is not list or not 1 <= len(units) <= 32:
        raise ValueError('관측 유닛 1~32개 필요')
    indexed = {}
    for row in units:
        _shape(row, ('unit_id', 'frame_id', 'attributes', 'buff_counts'))
        uid = _int(row['unit_id'], 1, 10**12, '관측 유닛')
        if uid in indexed or type(row['frame_id']) is not int or row['frame_id'] != frame:
            raise ValueError('중복 유닛 또는 다른 관측 프레임')
        attrs = row['attributes']
        allowed = {'initial_attack', 'base_defense', 'current_attack', 'current_defense', 'current_raw_behit_damage_permille',
                   'initial_max_hp', 'initial_raw_critical_damage_permille', 'initial_defense', 'current_special_shield', 'current_hp', 'current_max_hp'}
        if type(attrs) is not dict or set(attrs)-allowed:
            raise ValueError('관측 능력치 항목 오류')
        attrs = {k: _number(v, k) for k,v in attrs.items()}
        if any(v < 0 for k,v in attrs.items() if k != 'current_raw_behit_damage_permille'):
            raise ValueError('음수 능력치 금지')
        counts = row['buff_counts']
        if type(counts) is not list or len(counts) > 256:
            raise ValueError('관측 버프 목록 오류')
        indexed_counts = {}
        for item in counts:
            _shape(item, ('buff_id', 'count'))
            bid = _int(item['buff_id'], 1, 10**12, '버프 ID')
            if bid in indexed_counts:
                raise ValueError('중복 버프 관측')
            indexed_counts[bid] = _int(item['count'], 0, 9999 if compound is not None and bid == 106307111 else 999, '명시 버프 카운트')
        indexed[uid] = (attrs, indexed_counts)
    if set(roles.values())-set(indexed):
        raise ValueError('역할 유닛 관측 누락')
    _, _, f3, f7, _ = FORMULAS[formula_id]
    defaults = _ROLES_REVIEWED.get(formula_id, {})
    if type(bindings) is not dict or set(bindings)-set(f3+f7) or set(f3+f7)-set(bindings)-set(defaults):
        raise ValueError('원본 수식 참조 역할 입력 불일치')
    chosen = {}
    prefix_units = {}
    operands = {}
    for token in f3+f7:
        role = bindings.get(token, defaults.get(token))
        if type(role) is not str or role not in roles:
            raise ValueError('참조 역할 명시 필요')
        required = _ROLES_REVIEWED.get(formula_id, {}).get(token)
        if required is not None and role != required:
            raise ValueError('검토된 표시 참조 역할 불일치')
        uid = roles[role]
        # Scope prefix consistency to each field family: Field3 and Field7
        # do not have a proven common namespace.
        group = (3 if token in f3 else 7, token.split(':',1)[0])
        if group in prefix_units and prefix_units[group] != uid:
            raise ValueError('동일 수식 참조 그룹 유닛 불일치')
        prefix_units[group] = uid
        attrs, counts = indexed[uid]
        if token in f3:
            key = _BASIS[formula_id][token]
            if key not in attrs:
                raise ValueError('필요한 초기/기초/현재 능력치 관측 누락')
            value = attrs[key]
            details = dict(attribute=key)
        else:
            key = int(token.rsplit(':',1)[1])
            if key not in counts:
                raise ValueError('버프 카운트 관측 누락 (0도 명시 필요)')
            value = counts[key]
            details = dict(buff_id=key)
        operands[token] = value
        chosen[token] = dict(role=role, unit_id=uid, frame_id=frame, value=value,
                             role_evidence='display_review' if required else 'caller_selected',
                             role_defaulted=token not in bindings, **details)
    result = calculate_formula_operands(revision=revision, doll_id=doll_id, rank=rank,
                                        formula_id=formula_id, operands=operands, confirmed=confirmed)
    return dict(result, frame_id=frame, binding_trace=chosen, observation_context=True,
                scope='Caller-observed frame and selected roles only; no global token semantics, legal state, automatic activation or damage scoring confirmed.')
