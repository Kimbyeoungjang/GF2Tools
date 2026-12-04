"""Reviewed auxiliary trait magnitudes; never add to outgoing damage implicitly.

Auras are non-stacking candidates, not resolved receiver buffs. Stat effects
are separated from panel values. Dynamic event effects are inspected separately.
"""
from .combat_effect_rules import REVISION
from .combat_remolding_effects import aggregate_remolding_option_ids, supported_remolding_hit_rules

_RULES = {}


def _register(group, values, channels, scope, condition=None):
    for level, value in enumerate(values, 1):
        _RULES[group*100+level] = {'scope':scope,'channels':{channel:value for channel in channels},
                                   'condition':condition or {}}


for group, channels in ((11001,('max_hp_bonus',)),(11002,('defense_bonus',)),(14001,('attack_bonus',))):
    _register(group,(8,12,20,24,32,36),channels,'panel_unresolved')
_register(13004,(4,6,10,12,16,18),('attack_bonus','max_hp_bonus'),'panel_unresolved')
_register(12001,(12,16,24,28,36,40),('crit_damage_bonus_pp',),'panel_unresolved')
_register(24011,(10,20,30),('crit_rate_bonus_pp',),'panel_unresolved')
_register(13003,(15,20,30,35,45,50),('healing_given','shield_given'),'auxiliary')
for group, kind in ((11003,'single'),(11004,'area')):
    _register(group,(-20,-25,-35,-40,-50,-55),('received_damage',),'auxiliary',{'incoming_kind':kind})
for i, element in enumerate(('fire','ice','acid','water','electric','physical'),1):
    _register(21000+i,(-2,-4,-6,-8,-10),('received_damage',),'auxiliary',{'incoming_element':element})
    _register(23000+i,(1,3,5,7,9),('damage_bonus_percent',),'nonstacking_ally_aura',{'element':element})
for group, condition in ((21007,{'nearby_enemy_count_min':2}),(21008,{'nearby_enemy_count':1})):
    _register(group,(-2,-5,-8,-11,-14),('received_damage',),'auxiliary',condition)
_register(21009,(-4,-8),('received_damage',),'auxiliary',{'attacker_boss':True})
_register(21010,(-3,-6,-9),('received_damage',),'auxiliary',{'attacker_within_3':True})
_register(13001,(3,4,6,7,9,10),('attack_bonus',),'nonstacking_ally_aura')
_register(13002,(3,4,6,7,9,10),('max_hp_bonus',),'nonstacking_ally_aura')


def auxiliary_remolding_rules():
    from copy import deepcopy
    return deepcopy(_RULES)


def inspect_remolding_loadout(*, revision, rolled_option_ids):
    """Show one capped level per group; report all exclusions explicitly."""
    if revision!=REVISION:
        raise ValueError('리몰딩 참조 리비전 오류')
    hit = supported_remolding_hit_rules()
    aux = auxiliary_remolding_rules()
    from .combat_remolding_dynamic import dynamic_remolding_rules
    dynamic = dynamic_remolding_rules()
    rows = aggregate_remolding_option_ids(rolled_option_ids)
    for row in rows:
        oid = row['option_id']
        if oid in hit:
            row.update(scope='conditional_hit',rule=hit[oid])
        elif oid in aux:
            row.update(scope=aux[oid]['scope'],rule=aux[oid])
        elif oid in dynamic:
            row.update(scope='explicit_dynamic_event',rule=dynamic[oid])
        else:
            row.update(scope='dynamic_unmodeled',rule=None)
    return {'revision':revision,'scope':'effective level and reviewed magnitudes only; auxiliary values in tenths of a percentage point; dynamic rules listed separately; no stat rebasing, aura stacking, automatic state or combat execution',
            'traits':rows}


def inspect_remolding_auras(*, revision, members, selected_providers):
    """Expose nonstacking candidates and explicit receiver-independent selection.

    Provider priority between unequal levels is not known. Report the set of
    possible magnitudes rather than guessing max/last. This does not apply any
    aura to a panel or assert that a receiver is eligible.
    """
    from decimal import Decimal
    from .combat_remolding_effects import plan_remolding_ids
    if revision != REVISION or not isinstance(members, dict) or not 1 <= len(members) <= 12:
        raise ValueError('리몰딩 오라 제대 및 리비전 오류')
    if not isinstance(selected_providers, dict):
        raise ValueError('명시적 오라 제공자 입력 오류')
    aux = auxiliary_remolding_rules()
    groups = {}
    for pos, ids in members.items():
        if not isinstance(pos, str) or pos not in {str(i) for i in range(1,13)}:
            raise ValueError('제대 위치 오류')
        plan_remolding_ids(ids)
        for oid in ids:
            rule = aux.get(oid)
            if not rule or rule['scope'] != 'nonstacking_ally_aura':
                continue
            group = str(oid//100)
            groups.setdefault(group, {})[pos] = {'option_id':oid, 'channels':rule['channels'], 'condition':rule['condition']}
    if set(selected_providers)-set(groups):
        raise ValueError('존재하지 않는 오라 그룹 선택')
    results = {}
    for group, candidates in sorted(groups.items()):
        selected = selected_providers.get(group)
        if group in selected_providers and (not isinstance(selected,str) or selected not in candidates):
            raise ValueError('해당 오라를 보유하지 않은 제공자')
        magnitudes = sorted({v for row in candidates.values() for v in row['channels'].values()})
        results[group] = {'providers':candidates, 'possible_percent_values':[Decimal(v)/10 for v in magnitudes],
                          'explicit_provider':selected,
                          'selected_channels_tenth_percent':candidates[selected]['channels'] if selected is not None else None,
                          'priority_needed':len(magnitudes)>1 and selected is None}
    return {'revision':revision,'groups':results,'scope':'nonstacking candidates only; explicit provider selection is a caller assertion; no receiver eligibility, runtime priority or automatic propagation'}
