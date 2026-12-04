"""Conditional schedule state transitions and integration with comparison tokens."""
from copy import deepcopy

import pytest

from test_combat_acid_joint_schedule import action, plan, prepared, request
from test_owned_weapons import inventory

SID = 10510501


def model(vid, **changes):
    rule = dict(skill_id=SID, initial_cooldown=0, cost=2, gain=0, cooldown=1, extra_grants=0)
    unit = dict(doll_id=1051, point_cap=6, initial_points=3, turn_gain=2, turn_cooldown_tick=1, skills=[rule])
    unit.update(changes)
    return dict(variant_id=vid, units=[unit], effects=[])


def schedule():
    s = request()
    s['state_models'] = [model('current'), model('joint-1')]
    return s


def state_report(b, s):
    return plan(b,s)['joint_schedule']['state_replay']


def test_multitarget_cost_once_and_turn_tick():
    b,_ = inventory()
    r = state_report(b,schedule())
    assert r['all_legal_under_supplied_rules'] and not r['actual_game_rules_confirmed']
    for v in r['variants']:
        assert len(v['actions'])==2
        assert [a['spent_points'] for a in v['actions']]==[2,2]
        assert v['actions'][0]['after_cast']['points']==1
        assert v['actions'][1]['before']['points']==3
        assert v['actions'][1]['before']['cooldowns'][str(SID)]==0
        assert v['final_state']['1051']['points']==1


def test_comparison_blocked_only_by_one_variant():
    b,_=inventory()
    s=schedule()
    s['state_models'][1]['units'][0]['skills'][0]['cooldown']=2
    cases=prepared(b,s)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='blocked_conditional_state'
    assert not r['joint_evaluation']['variants'] and not r['joint_schedule']['round_totals']
    rows=r['joint_schedule']['state_replay']['variants']
    assert rows[0]['status']=='legal_under_supplied_rules'
    assert rows[1]['blocked_action']['reasons']==['cooldown_active']
    assert rows[1]['blocked_action']['turn']==2


def test_legal_comparison_and_backward_compatibility():
    b,_=inventory()
    s=schedule()
    cases=prepared(b,s)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    legacy=request()
    old=plan(b,legacy,prepared(b,legacy))
    assert r['joint_evaluation']==old['joint_evaluation']
    assert r['joint_schedule']['round_totals']==old['joint_schedule']['round_totals']


def test_effects_and_extra_credit():
    b,_=inventory()
    s=schedule()
    s['rounds']=[[action(),action(kind='extra')]]
    e=dict(turn=1,after_action=1,source_id=5,doll_id=1051,point_gain=9,
           cooldown_reductions=[dict(skill_id=SID,amount=9)],extra_grants=1)
    for m in s['state_models']:
        m['effects']=[deepcopy(e)]
    r=state_report(b,s)
    assert r['all_legal_under_supplied_rules']
    for v in r['variants']:
        first,second=v['actions']
        assert first['external_effects'][0]['after']['points']==6
        assert second['before']['extra_actions']==1
        assert second['after_cast']['extra_actions']==0
        assert second['after_cast']['points']==4


def test_extra_credit_expires_between_turns():
    b,_=inventory()
    s=schedule()
    s['rounds'][1].append(action(kind='extra'))
    for m in s['state_models']:
        m['effects']=[dict(turn=1,after_action=1,source_id=1,doll_id=1051,point_gain=0,cooldown_reductions=[],extra_grants=1)]
        m['units'][0]['skills'][0].update(cost=0,cooldown=0)
    r=state_report(b,s)
    assert not r['all_legal_under_supplied_rules']
    assert all(v['blocked_action']['reasons']==['no_extra_action_credit'] for v in r['variants'])


def test_spend_all_and_cap():
    b,_=inventory()
    s=schedule()
    for m in s['state_models']:
        m['units'][0]['skills'][0].update(cost='all',gain=20)
    r=state_report(b,s)
    assert all([a['spent_points'] for a in v['actions']]==[3,6] for v in r['variants'])
    assert all(v['final_state']['1051']['points']==6 for v in r['variants'])


def test_insufficient_points_no_partial_cast():
    b,_=inventory()
    s=schedule()
    s['state_models'][0]['units'][0]['initial_points']=1
    v=state_report(b,s)['variants'][0]
    assert v['blocked_action']['reasons']==['insufficient_points']
    assert not v['actions'] and v['final_state']['1051']['points']==1


def test_tokens_bind_state_assumptions_and_model_order():
    b,_=inventory()
    s=schedule()
    r=plan(b,s)
    s['state_models'].reverse()
    assert plan(b,s)==r
    cases=prepared(b,s)
    s['state_models'][0]['units'][0]['turn_gain']=3
    with pytest.raises(ValueError,match='토큰'):
        plan(b,s,cases)


@pytest.mark.parametrize('edit', [
    lambda s:s['state_models'].pop(),
    lambda s:s['state_models'].append(s['state_models'][0]),
    lambda s:s['state_models'][0]['units'].clear(),
    lambda s:s['state_models'][0]['units'][0]['skills'].clear(),
    lambda s:s['state_models'][0]['units'][0].update(initial_points=True),
    lambda s:s['state_models'][0]['units'][0].update(point_cap=1),
    lambda s:s['state_models'][0]['units'][0]['skills'][0].update(cost=-1),
    lambda s:s['state_models'][0]['units'][0]['skills'][0].update(skill_id=1),
    lambda s:s['state_models'][0]['units'][0]['skills'][0].update(cooldown=None),
])
def test_incomplete_invalid_rules(edit):
    b,_=inventory()
    s=schedule()
    edit(s)
    with pytest.raises(ValueError):
        plan(b,s)


@pytest.mark.parametrize('change', [dict(after_action=2),dict(doll_id=1052),dict(point_gain=-1),
    dict(cooldown_reductions=[dict(skill_id=1,amount=1)]),dict(source_id=True)])
def test_invalid_external_effect(change):
    b,_=inventory()
    s=schedule()
    e=dict(turn=1,after_action=1,source_id=1,doll_id=1051,point_gain=0,cooldown_reductions=[],extra_grants=0)
    e.update(change)
    s['state_models'][0]['effects']=[e]
    with pytest.raises(ValueError):
        plan(b,s)


def test_duplicate_source_and_pre_turn_effect():
    b,_=inventory()
    s=schedule()
    e=dict(turn=1,after_action=0,source_id=1,doll_id=1051,point_gain=1,cooldown_reductions=[],extra_grants=0)
    s['state_models'][0]['effects']=[e]
    v=state_report(b,s)['variants'][0]
    assert v['actions'][0]['before']['points']==4
    s['state_models'][0]['effects'].append(deepcopy(e))
    with pytest.raises(ValueError,match='중복'):
        plan(b,s)


def test_utility_action_grants_extra_and_has_no_hit_case():
    b,_=inventory()
    s=schedule()
    s['rounds']=[[action(skill_position=4,target_ids=[]),action(kind='extra')]]
    for m in s['state_models']:
        m['units'][0]['skills'].append(dict(skill_id=10510701,initial_cooldown=0,cost=1,gain=0,cooldown=0,extra_grants=1))
    cases=prepared(b,s)
    r=plan(b,s,cases)
    p=r['joint_schedule']
    assert len(p['mapping'])==2 and all(x['action_index']==2 for x in p['mapping'])
    assert [c['skill_id'] for c in p['cast_mapping']]==[10510701,SID]
    assert all(v['final_state']['1051']['points']==0 for v in p['state_replay']['variants'])
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    raw=p['state_source_references'][0]['skills']
    assert all(not x['cost_confirmed'] and not x['cooldown_confirmed'] for x in raw)


def test_utility_only_turn_gets_zero_direct_damage():
    b,_=inventory()
    s=schedule()
    s['rounds']=[[action(skill_position=2,target_ids=[])],[action()]]
    for m in s['state_models']:
        m['units'][0]['skills'].append(dict(skill_id=10510401,initial_cooldown=0,cost=1,gain=0,cooldown=4,extra_grants=0))
    r=plan(b,s,prepared(b,s))
    assert len(r['joint_schedule']['round_totals'])==4
    assert all(set(t['exact_expected_totals'].values())=={'0'} for t in r['joint_schedule']['round_totals'] if t['turn']==1)


@pytest.mark.parametrize('edit', [lambda s:s['rounds'][0][0].update(target_ids=[]),
    lambda s:s['rounds'][0][0].update(skill_position=2),
    lambda s:s.update(rounds=[[action(skill_position=4,target_ids=[])]]),
    lambda s:s.pop('state_models')])
def test_reject_utility_without_matching_rules_or_direct_hits(edit):
    b,_=inventory()
    s=schedule()
    s['rounds']=[[action(skill_position=4,target_ids=[]),action(kind='extra')]]
    edit(s)
    with pytest.raises(ValueError):
        plan(b,s)


def test_cross_actor_effect_and_independent_cooldowns():
    from gf2_account_import.doll_growth_catalog import core_models
    from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments
    from test_combat_acid_account_auto_experiments import options
    from test_team_account import synthetic
    from test_owned_weapons import REV
    b,_=inventory()
    other=synthetic(1052,0,None)
    other.rows['dolls.csv'][0]['weapon_uid']='987654322'
    b.rows['weapons.csv'][1].update(equipped_doll_id='1052',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1052]),core_level='60')
    other.rows['doll_core_slots.csv']=[dict(doll_id='1052',slot=str(i),uid='0') for i in range(1,7)]
    for name,rows in other.rows.items():
        b.rows[name].extend(rows)
    s=schedule()
    s['rounds']=[[action(),action(doll_id=1052,skill_position=2)]]
    for m in s['state_models']:
        m['units'].append(dict(doll_id=1052,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,
            skills=[dict(skill_id=10520401,initial_cooldown=1,cost=2,gain=0,cooldown=6,extra_grants=0)]))
        m['effects']=[dict(turn=1,after_action=1,source_id=1,doll_id=1052,point_gain=2,
                           cooldown_reductions=[dict(skill_id=10520401,amount=1)],extra_grants=0)]
    r=plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1052],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=[],schedule=s)['joint_schedule']
    for v in r['state_replay']['variants']:
        assert v['status']=='legal_under_supplied_rules'
        assert v['actions'][1]['before']['points']==2
        assert v['final_state']['1052']['cooldowns']['10520401']==6
        assert v['final_state']['1051']['cooldowns'][str(SID)]==1


def test_same_actor_different_skill_cooldowns():
    b,_=inventory()
    s=schedule()
    s['rounds']=[[action(),action(skill_position=1,kind='extra')]]
    for m in s['state_models']:
        m['units'][0]['skills'][0]['extra_grants']=1
        m['units'][0]['skills'].append(dict(skill_id=10510101,initial_cooldown=0,cost=0,gain=2,cooldown=0,extra_grants=0))
    r=state_report(b,s)
    for v in r['variants']:
        assert v['status']=='legal_under_supplied_rules'
        assert v['final_state']['1051']['cooldowns']=={'10510101':0,'10510501':1}
        assert v['final_state']['1051']['points']==3
