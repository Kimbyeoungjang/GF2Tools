"""Display-reviewed opcode106 amount/cap components; no shield mutation."""
from fractions import Fraction

from ..combat_formula_research import _number
from ..combat_key_effects import REVISION
from .receipts import _shape

# Buff ID: (basis label, raw permille, cap label, cap permille).
# Basis values are explicitly observed and not automatically bound to units.
SHIELD_COMPONENTS = {
    65072: ('current_hp', 100, None, None),
    620105011: ('max_hp', 120, None, None),
    620105021: ('max_hp', 130, None, None),
    620105031: ('max_hp', 150, None, None),
    67842801: ('max_hp', 100, None, None),
    67132011: ('attack', 1200, None, None),
    67132021: ('attack', 1200, None, None),
    628338031: ('max_hp', 500, None, None),
    689500241: ('max_hp', 100, None, None),
    689500251: ('max_hp', 150, None, None),
    67827021: ('max_hp', 50, None, None),
    6000221: ('damage_record', 500, None, None),
    202100031: ('attack', 1500, 'max_hp', 3000),
    10650801: (None, None, 'initial_attack', 2000),
    10650802: (None, None, 'initial_attack', 2000),
    10650803: (None, None, 'initial_attack', 3000),
}


def calculate_shield_component(*, revision, buff_id, operands, confirmed):
    if revision != REVISION or confirmed is not True or type(buff_id) is not int or buff_id not in SHIELD_COMPONENTS:
        raise ValueError('검토된 보호막 ID 및 원본 리비전 확인 필요')
    amount_basis, amount_rate, cap_basis, cap_rate = SHIELD_COMPONENTS[buff_id]
    fields = tuple(k for k, b in (('amount_basis', amount_basis), ('cap_basis', cap_basis)) if b is not None)
    _shape(operands, fields)
    values = {k: Fraction(_number(v, k)) for k, v in operands.items()}
    if any(v < 0 for v in values.values()):
        raise ValueError('음수 보호막 기준값 금지')
    amount = values['amount_basis'] * amount_rate / 1000 if amount_basis else None
    cap = values['cap_basis'] * cap_rate / 1000 if cap_basis else None
    limited = min(amount, cap) if amount is not None and cap is not None else amount
    return dict(revision=revision, buff_id=buff_id, amount_basis=amount_basis, cap_basis=cap_basis,
                amount_permille=amount_rate, cap_permille=cap_rate,
                exact_nominal_amount=None if amount is None else str(amount),
                exact_nominal_cap=None if cap is None else str(cap),
                exact_capped_amount=None if limited is None else str(limited),
                runtime_binding_confirmed=False, activation_confirmed=False,
                shield_mutation=False, damage_scoring=False)
