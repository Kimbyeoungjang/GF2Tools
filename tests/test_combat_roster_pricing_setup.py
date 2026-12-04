"""Static routing/setup reduction must not change validated combat results."""
from copy import deepcopy
from decimal import Decimal
from types import MappingProxyType

import pytest
from gfl2tool.services import combat_key_events as gains, combat_key_timeline as cooldowns
from gfl2tool.services.combat_key_effects import REVISION
from gfl2tool.services.doll_combat import buff_damage as damage, roster_search
from gfl2tool.services.doll_combat.team_replay_memo import _freeze
from test_combat_roster_replay_memo import scenario
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY
from test_buff_damage import event, hit, run


def full_gain_rules():
    result = {i: dict(skill_id=gains.KEY_CATALOG[i][1], event='confirmed_battle_start_gain',
                      nominal_remolding_points=3, limit='once_per_replay') for i in sorted(gains._START)}
    result.update({i: dict(skill_id=gains.KEY_CATALOG[i][1], event=event,
                           nominal_remolding_points=points, limit=limit)
                   for i,(event,points,limit) in sorted(gains._EXTRA.items())})
    for kid, cap in gains._TURN_LIMITS.items():
        result[kid]['max_occurrences_per_turn'] = cap
    return result


def full_cooldown_rules():
    return {kid: dict(skill_id=cooldowns.KEY_CATALOG[kid][1], command_record=record,
                      source_selector=selector, target_skill_ids=list(targets), operation=operation,
                      reduction=reduction, once_per_replay=once)
            for kid,(record,selector,targets,operation,reduction,once) in sorted(cooldowns._COOLDOWNS.items())}


def test_public_catalogs_and_equipped_subsets():
    a, b = full_gain_rules(), full_cooldown_rules()
    assert list(gains.key_event_rules().items()) == list(a.items())
    assert list(cooldowns.key_cooldown_rules().items()) == list(b.items())
    for kid in a.keys() | b.keys():
        assert gains._equipped_event_rules([kid]) == ({kid:a[kid]} if kid in a else {})
        assert cooldowns._equipped_cooldown_rules([kid]) == ({kid:b[kid]} if kid in b else {})
    gains.key_event_rules().clear()
    next(iter(cooldowns.key_cooldown_rules().values()))['target_skill_ids'].clear()
    assert gains.key_event_rules() == a and cooldowns.key_cooldown_rules() == b


@pytest.mark.parametrize('bad_keys', [None, (), [True], [0], [921024,921024]])
def test_empty_events_do_not_bypass_loadout_validation(bad_keys):
    with pytest.raises(ValueError):
        gains.replay_key_events(revision=REVISION, key_ids=bad_keys, events=[])
    with pytest.raises(ValueError):
        cooldowns.replay_key_timeline(revision=REVISION, key_ids=bad_keys, initial_points=3,
                                       point_cap=6, initial_cooldowns=[], events=[])


def test_duplicate_variant_checked_without_events():
    with pytest.raises(ValueError, match='동일 대상'):
        cooldowns.replay_key_timeline(revision=REVISION, key_ids=[921024], initial_points=3,
            point_cap=6, initial_cooldowns=[dict(skill_id=s,remaining=1) for s in (10240401,10240402)], events=[])


def test_empty_gain_path_and_real_gain_path(monkeypatch):
    calls=[]; original=cooldowns.replay_key_events
    def counted(**kw):
        calls.append(kw); return original(**kw)
    monkeypatch.setattr(cooldowns,'replay_key_events',counted)
    base=dict(revision=REVISION,key_ids=[921042],initial_points=5,point_cap=6,initial_cooldowns=[])
    assert cooldowns.replay_key_timeline(**base,events=[dict(event='confirmed_external_gain',points=2)])['wasted_gain']==1
    assert not calls
    receipt=dict(event=full_gain_rules()[921042]['event'],key_id=921042,occurrence=1)
    result=cooldowns.replay_key_timeline(**base,events=[dict(event='key_gain',receipt=receipt)])
    assert result['remaining_points']==6 and result['wasted_gain']==1 and len(calls)==1
    with pytest.raises(ValueError):
        cooldowns.replay_key_timeline(**base,events=[dict(event='key_gain',receipt=receipt)]*2)


@pytest.mark.parametrize('value',[{}, {'x':True}, {'x':1}, {'x':Decimal('1.00')}, {'x':-0.0},
                                  {'x':[1,{'z':False}]}, {1:'a'}, {'x':1,'y':2}, {'y':2,'x':1}])
def test_numeric_key_exactly_matches_original(value):
    assert damage._numeric_input_key(value)==_freeze(value)


def test_projection_routes_are_immutable_and_receipts_fresh():
    routes=damage._projection_channels('attacker','fire','single')
    assert isinstance(routes,MappingProxyType)
    with pytest.raises(TypeError): routes['attack_percent']='damage_bonus_percent'
    row=dict(recipient_id=1,additive_scalar_subset={},active_buffs=[dict(buff_id=1,source_unit_id=2,
        scalar_subset=[dict(channel='outgoing_fire_percent',value=Decimal(10))],
        conditional_scalar_subset=[dict(channel='attack_percent',value=Decimal(20),required_skill_category=2)])])
    args=dict(role='attacker',element='fire',attack_type='single')
    first=damage._project(row,**args,skill_category=2)
    assert first[0]=={'damage_bonus_percent':10,'attack_buff_percent':20}
    first[1].clear(); first[0].clear()
    assert damage._project(row,**args,skill_category=3)[0]=={'damage_bonus_percent':10}
    with pytest.raises(ValueError): damage._project(row,**args)
    assert damage._project(row,**args,skill_category=2)[0]=={'damage_bonus_percent':10,'attack_buff_percent':20}


def test_damage_and_roster_match_full_setup(monkeypatch):
    e=[event(1,1,10410701,1,201103,1),event(2,2,10170701,1,202202,9)]
    h=[hit(0),hit(1),hit(2),hit(2,element='fire')]
    d=large_data(); d.update(turns=4,turn_boundary=deepcopy(BOUNDARY)); s=scenario(d,d['pool'])
    expected=run(e,h); path=roster_search._evaluate_paths(s,8,'adaptive')
    monkeypatch.setattr(gains,'_equipped_event_rules',lambda ids:full_gain_rules())
    monkeypatch.setattr(cooldowns,'_equipped_cooldown_rules',lambda ids:full_cooldown_rules())
    monkeypatch.setattr(damage,'_numeric_input_key',_freeze)
    monkeypatch.setattr(damage,'_projection_channels',damage._projection_channels.__wrapped__)
    assert run(e,h)==expected
    assert roster_search._evaluate_paths(s,8,'adaptive')==path
