from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from gfl2tool.services.doll_combat.registry import KEY_EFFECTS, HIT_GUARDS, PROPERTY_ELEMENTS, PARTIAL_KEYS
from gfl2tool.services.doll_combat.team_keys import TeamKeys
from gfl2tool.services.doll_combat.team_resources import TeamResources
from test_team_survival import e, m, start, run, hit
from test_team_resources import init
from test_team_followup_mechanics import maki, critbuff


def load(n, u, *ids):
    return e(n, 'team_key_loadout', unit_id=u, key_ids=list(ids))


def confirm(n, u, h, confirmations, **guards):
    return e(n, 'team_key_hit', unit_id=u, hit_occurrence=h, confirmations=confirmations, guard_state=guards)


# Independent projection map, not imported from the new bridge.
DIRECT = dict(hit_damage='damage_bonus_percent', target_damage_taken='damage_bonus_percent',
              outround_dam='damage_bonus_percent', aoe_dam='damage_bonus_percent',
              crit_mult='crit_damage_bonus_pp', crit_rate='crit_rate_bonus_pp',
              attack_buff='attack_buff_percent', defense_ignore='defense_ignore_percent')


@pytest.mark.parametrize('kid', sorted(KEY_EFFECTS))
@pytest.mark.parametrize('active', [False, True])
def test_every_reviewed_key_rule(kid, active):
    did = KEY_CATALOG[kid][3] if KEY_CATALOG[kid][0] != 2 else 1022
    roster = {1: m(1, did)}
    keys = TeamKeys('1216453', roster)
    resources = TeamResources('1216453', roster)
    keys.apply(load(1, 1, kid), 0, {}, resources)
    element, typ, guards = 'physical', 'single', {}
    # Pick a concrete compatible observation for each published rejection guard.
    for field, op, value, _ in HIT_GUARDS.get(kid, ()):
        if field == 'element':
            element = value[0] if op == 'not_in' and value[0] is not None else value[1] if op == 'not_in' else 'ice'
        elif field == 'damage_kind':
            typ = next(x for x in value if x is not None)
        elif field == 'hp_permille':
            guards[field] = 1000
        else:
            guards[field] = not value
    if kid in PROPERTY_ELEMENTS:
        element = PROPERTY_ELEMENTS[kid][1]
    confirmations = {f'{kid}:{bid}': (active if cap == 1 else cap if active else 0)
                     for bid, _, _, _, cap, _ in KEY_EFFECTS[kid]}
    h = dict(hit(2, 1)['hit'], element=element, attack_type=typ)
    origin = {2: dict(hit=h, turn=1, index=0, kind='confirmed_hit')}
    result = keys.apply(confirm(3, 1, 2, confirmations, **guards), 1, origin, resources)
    expected = Counter()
    for _, _, units, channel, cap, _ in KEY_EFFECTS[kid]:
        if active and channel in DIRECT:
            expected[DIRECT[channel]] += Fraction(abs(units)*cap, 10)
    ignore = expected.pop('defense_ignore_percent', 0)
    assert result['defense_ignore_percent'] == ignore
    assert result['applied_effects'] == expected
    assert result['key_effects']['unmodeled_key_ids'] == ([kid] if kid in PARTIAL_KEYS else [])
    assert keys.damage_receipts(origin)[0] == result


def test_transferable_common_and_unmodeled_extension_kept_separate():
    # Type 4/5 have no reviewed hit rules in this snapshot.
    unsupported = [k for k,v in KEY_CATALOG.items() if v[0] in (4,5) and v[3]==1022]
    ids = [901051] + unsupported[:1]
    es = [load(1, 1, *ids), start(2), hit(3, 1), confirm(4, 1, 3, {'901051:105109072': True})]
    original = deepcopy(es)
    out = run(es, [m(1, 1022)])
    assert es == original
    assert out['expected_total'] == dict(before=1056, after=1056)
    assert out['team_key_loadouts'][1]['unmodeled_key_ids'] == unsupported[:1]
    assert out['hits'][0]['key_receipt']['applied_effects'] == {'damage_bonus_percent':20}


def test_defense_ignore_combines_with_active_buff():
    h = hit(4, 1)
    h['hit'].update(selection=dict(rank=0, skill_id=10370101), target_base_defense=500)
    es = [load(1, 1, 203702), start(2), e(3, 'observe_active', source_unit_id=2, skill_id=10170701,
          source_skill_id=10170701, command_index=1, buff_id=202202, recipient_id=99, observed_stacks=1,
          remaining_confirmed_ticks=None), h, confirm(5, 1, 4, {'203702:103709051':True})]
    out = run(es, [m(1,1037),m(2,1017)])['hits'][0]
    assert out['key_adjusted_base_defense']==350
    assert out['projected_target_defense']==455
    for side, d in [('before',350),('after',455)]:
        raw=Fraction(1000**2,1000+d)*Fraction(out['skill_multiplier'])
        assert Fraction(out[side]['expected_damage'])==Fraction(4,5)*ceil(raw)+Fraction(1,5)*ceil(raw*Fraction(3,2))


def test_maki_first_probability_includes_key_and_buff():
    es = [load(1,1,901055),start(2),critbuff(3),maki(4,5),confirm(5,1,4,{'901055:105509071':True}),
          maki(6,5,4),confirm(7,1,6,{'901055:105509071':False})]
    out=run(es,[m(1,1034,5),m(2,1070)])
    branches=out['hits'][1]['conditional_critical_branches']
    assert branches['before']['first_critical_probability']==Decimal('.3')
    assert branches['after']['first_critical_probability']==Decimal('.5')


@pytest.mark.parametrize('events', [
    [load(1,1,203702)],  # foreign unique key
    [load(1,1,901051,901051)],
    [load(1,1,901051),load(2,1,901051)],
    [start(),hit(2,1),load(3,1,901051)],
    [load(1,1,901051),start(2),hit(3,1)],
    [load(1,1,901051),start(2),hit(3,1),confirm(4,1,3,{})],
    [load(1,1,901051),start(2),hit(3,1),confirm(4,1,3,{'901051:105109072':1})],
    [load(1,1,901051),start(2),hit(3,1),confirm(4,1,3,{'901051:105109072':True},element='fire')],
    [load(1,1,901027),start(2),hit(3,1),confirm(4,1,3,{'901027:10270907':True})],
    [load(1,1,901027),start(2),hit(3,1),confirm(4,1,3,{'901027:10270907':True},out_of_turn=False)],
    [load(1,1,901027),start(2),hit(3,1),confirm(4,1,3,{'901027:10270907':True},out_of_turn=1)],
    [load(1,1,901051),start(2),hit(3,1),start(4,2),confirm(5,1,3,{'901051:105109072':True})],
    [load(1,1,901051),start(2),hit(3,1),confirm(4,1,3,{'901051:105109072':False}),confirm(5,1,3,{'901051:105109072':True})],
    [load(1,1,901051),init(2,1,keys=[901027])],
    [init(1,1,keys=[901027]),load(2,1,901051)],
])
def test_bad_event_sequences(events):
    with pytest.raises(ValueError):run(events,[m(1,1022)])


def test_resource_keys_same_multiset_both_orders():
    for events in ([load(1,1,901051,901027),init(2,1,keys=[901027,901051])],
                   [init(1,1,keys=[901027,901051]),load(2,1,901051,901027)]):
        assert run(events,[m(1,1022)])['team_key_loadouts'][1]['key_ids']==[901051,901027]


def test_unregistered_member_unchanged():
    es=[load(1,1,901051),start(2),hit(3,2)]
    out=run(es,[m(1,1022),m(2,1022)])
    assert out['expected_total']==dict(before=880,after=880)
    assert 'key_receipt' not in out['hits'][0]


def test_same_buff_from_key_and_active_snapshot_rejected(monkeypatch):
    # Current reviewed key/scalar IDs are disjoint. Exercise the collision
    # barrier with a synthetic future snapshot rather than inventing a game ID.
    from gfl2tool.services.doll_combat import buff_damage
    snapshot = dict(history=[dict(occurrence=1, recipients=[dict(recipient_id=1,
        active_buffs=[dict(buff_id=105109072)], additive_scalar_subset={})])])
    monkeypatch.setattr(buff_damage, 'replay_team_buffs', lambda **kw: snapshot)
    key = dict(applied_effects={'damage_bonus_percent':Decimal(20)}, defense_ignore_percent=Decimal(0),
               key_effects=dict(effects=[dict(buff_id=105109072,active=True,included_in_hit=True)]))
    h = dict(hit(2,1)['hit'], after_occurrence=1)
    with pytest.raises(ValueError,match='동일 버프 중복'):
        buff_damage._compare_team_buff_damage(revision='1216453',members=[m(1,1022)],model=buff_damage.MODEL,
                                               events=[],hits=[h],key_receipts={0:key})


def test_area_guard_uses_hit_not_manual_input():
    es=[load(1,1,901083),start(2),hit(3,1),confirm(4,1,3,{'901083:108309071':True,'901083:10830907':True})]
    with pytest.raises(ValueError):run(es,[m(1,1022)])
    es[2]['hit']['attack_type']='area'
    assert run(es,[m(1,1022)])['hits'][0]['key_receipt']['applied_effects']=={'damage_bonus_percent':10}


def test_multiple_units_and_auxiliary_key_effect_not_counted():
    es=[load(1,1,901040),load(2,2,901051),start(3),hit(4,1),hit(5,2),
        confirm(6,1,4,{'901040:10400907':True}),confirm(7,2,5,{'901051:105109072':True})]
    out=run(es,[m(1,1022),m(2,1022)])
    assert [r['after']['expected_damage'] for r in out['hits']]==[880,1056]
    assert not out['hits'][0]['key_receipt']['key_effects']['effects'][0]['included_in_hit']


def test_key_confirmation_owner_not_other_unit():
    es=[load(1,1,901051),load(2,2,901051),start(3),hit(4,2),confirm(5,1,4,{'901051:105109072':True})]
    with pytest.raises(ValueError):run(es,[m(1,1022),m(2,1022)])
