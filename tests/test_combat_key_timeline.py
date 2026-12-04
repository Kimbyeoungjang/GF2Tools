import pytest
from gfl2tool.services.combat_key_effects import REVISION, resolve_key_effects
from gfl2tool.services.combat_key_events import key_event_rules, replay_key_events
from gfl2tool.services.combat_key_timeline import key_cooldown_rules, replay_key_timeline


def receipt(kid, occurrence=1, **extra):
    rule=key_event_rules()[kid]
    return {'event':rule['event'],'key_id':kid,'occurrence':occurrence,**extra}


def timeline(key_ids, events, points=3, cap=6, cooldowns=None):
    return replay_key_timeline(revision=REVISION,key_ids=key_ids,initial_points=points,point_cap=cap,
                               initial_cooldowns=cooldowns or [],events=events)


@pytest.mark.parametrize('kid,amount',[(200805,1),(201305,1),(203802,1),(921042,2),(921055,1)])
def test_new_confirmed_gains(kid,amount):
    assert replay_key_events(revision=REVISION,key_ids=[kid],events=[receipt(kid),receipt(kid,2)])['nominal_remolding_points']==2*amount


@pytest.mark.parametrize('kid,cap',[(208403,3),(921028,1),(921068,4)])
def test_turn_cap_and_next_turn(kid,cap):
    events=[receipt(kid,i+1,turn=1) for i in range(cap)]
    assert replay_key_events(revision=REVISION,key_ids=[kid],events=events+[receipt(kid,cap+1,turn=2)])['nominal_remolding_points']==cap+1
    with pytest.raises(ValueError,match='상한'):
        replay_key_events(revision=REVISION,key_ids=[kid],events=events+[receipt(kid,cap+1,turn=1)])
    with pytest.raises(ValueError):
        replay_key_events(revision=REVISION,key_ids=[kid],events=[receipt(kid,turn=2),receipt(kid,2,turn=1)])


def test_ally_receipts_per_unit_per_whole_turn():
    kid=207206
    events=[receipt(kid,1,whole_turn=1,source_unit=1),receipt(kid,2,whole_turn=1,source_unit=2),receipt(kid,3,whole_turn=2,source_unit=1)]
    assert replay_key_events(revision=REVISION,key_ids=[kid],events=events)['nominal_remolding_points']==3
    with pytest.raises(ValueError,match='유닛별'):
        replay_key_events(revision=REVISION,key_ids=[kid],events=events[:2]+[receipt(kid,3,whole_turn=1,source_unit=1)])


def test_gain_cap_spend_and_trace():
    kid=921042
    events=[{'event':'key_gain','receipt':receipt(kid)}, {'event':'confirmed_external_gain','points':2},
            {'event':'confirmed_spend','points':4},{'event':'key_gain','receipt':receipt(kid,2)}]
    result=timeline([kid],events,points=5)
    assert result['remaining_points']==4 and result['wasted_gain']==3
    assert [(r['points_before'],r['points_after']) for r in result['events']]==[(5,6),(6,6),(6,2),(2,4)]


@pytest.mark.parametrize('kid,rule',list(key_cooldown_rules().items()))
def test_named_cooldown_variant(kid,rule):
    sid=rule['target_skill_ids'][-1]
    event={'event':'key_cooldown','key_id':kid,'skill_id':sid,'occurrence':1}
    result=timeline([kid],[event],cooldowns=[{'skill_id':sid,'remaining':4}])
    assert result['cooldowns'][0]['remaining']==(0 if rule['operation']=='reset' else 4-rule['reduction'])
    if rule['once_per_replay']:
        with pytest.raises(ValueError,match='중복'):
            timeline([kid],[event,event|{'occurrence':2}],cooldowns=[{'skill_id':sid,'remaining':4}])
    else:
        assert timeline([kid],[event,event|{'occurrence':2}],cooldowns=[{'skill_id':sid,'remaining':1}])['cooldowns'][0]['remaining']==0


def test_timeline_mixed_cooldown_and_spend():
    kid=921024
    sid=10240401
    events=[{'event':'confirmed_spend','points':2}, {'event':'confirmed_cooldown_set','skill_id':sid,'remaining':4},
            {'event':'key_cooldown','key_id':kid,'skill_id':sid,'occurrence':1}, {'event':'confirmed_cooldown_elapsed','skill_id':sid,'units':1}]
    r=timeline([kid],events,cooldowns=[{'skill_id':sid,'remaining':0}])
    assert r['remaining_points']==1 and r['cooldowns'][0]['remaining']==1


@pytest.mark.parametrize('bad', ['unowned','wrong_target','unknown_initial','duplicate_variant','spend_too_much','bool','reverse','wrong_shape'])
def test_invalid_timeline(bad):
    kid=921024
    sid=10240401
    ids=[kid]
    events=[{'event':'key_cooldown','key_id':kid,'skill_id':sid,'occurrence':1}]
    cooldowns=[{'skill_id':sid,'remaining':3}]
    if bad=='unowned':ids=[]
    elif bad=='wrong_target':cooldowns=[{'skill_id':1,'remaining':3}];events[0]['skill_id']=1
    elif bad=='unknown_initial':cooldowns=[]
    elif bad=='duplicate_variant':cooldowns.append({'skill_id':10240402,'remaining':3})
    elif bad=='spend_too_much':events=[{'event':'confirmed_spend','points':4}]
    elif bad=='bool':events[0]['occurrence']=True
    elif bad=='reverse':events=[events[0]|{'occurrence':2},events[0]]
    elif bad=='wrong_shape':events[0]['extra']=1
    with pytest.raises(ValueError):timeline(ids,events,cooldowns=cooldowns)


def test_source_effect_channels_and_element():
    r=resolve_key_effects(revision=REVISION,key_ids=[921040],confirmations={'921040:104009084':True,'921040:104009085':True})
    assert [x['percent'] for x in r['effects']]==[50,30]
    assert not any(x['included_in_hit'] for x in r['effects'])
    with pytest.raises(ValueError):
        resolve_key_effects(revision=REVISION,key_ids=[901043],confirmations={'901043:10430907':True},hit_state={'element':'ice'})


def test_confirmed_target_crit_resistance():
    r=resolve_key_effects(revision=REVISION,key_ids=[203804],confirmations={'203804:103809041':True},hit_state={'target_defense_debuff':True})
    assert r['effects'][0]['percent']==15 and r['effects'][0]['channel']=='crit_rate'


def test_skill_command_catalog_is_structural_not_a_multiplier_override():
    from gfl2tool.services.combat_skill_command_catalog import SKILL_COMMAND_SUMMARY
    from gfl2tool.services.combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
    from gfl2tool.services.combat_skill_coefficients import coefficient_reference
    from collections import Counter
    assert len(SKILL_COMMAND_SUMMARY)==12609
    counts=Counter(row[3] for row in SKILL_COMMAND_SUMMARY.values())
    assert counts['coefficient_crosscheck_match']==len(SKILL_COEFFICIENTS)==1039
    assert counts['no_commands_in_field17']==5569
    assert counts['no_opcode1_in_field17']==4025
    for status in counts:
        sid=next(i for i,row in SKILL_COMMAND_SUMMARY.items() if row[3]==status)
        r=coefficient_reference(sid)
        assert r['source_command_summary']['classification']==status
        assert (r['multiplier'] is not None)==(status=='coefficient_crosscheck_match')
    assert coefficient_reference(999999999)['source_command_summary'] is None
