"""Account editor bounded extra-action hypotheses."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_editor import build_sequence_condition
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes, extra_action_template, effect_template
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from test_combat_acid_dummy_effects import setup, scenario, model
from test_combat_acid_dummy_lifecycle import OPTS
from test_combat_acid_dummy_multi import multi


def with_grant(args, *, target=1, trigger='cast_complete', support=False):
    r, rows, turns, e = args
    # Keep the adaptive tree bounded by removing direct critical branching.
    for row in rows:
        row['crit_rate_percent']='0'
    e['sequence_token']=effect_template(r,rows,turns,support=e['support'] is not None,acid=e['acid'] is not None,
        lifecycle='lifecycle' in (e['acid'] or {}),target_count=2 if 'multi_target' in (e['acid'] or {}) else 1)['sequence_token']
    op = build_sequence_condition(r,rows,turns,1,confirm_fixed_sequence=True)['scenario']['config']['conditions'][2]['operands']
    grant = dict(source_case_id=1, trigger=trigger, recipient_doll_id=1052, skill_id=10520401,
                 target_id=target, operands=[deepcopy(op),deepcopy(op)], support=None)
    if e['support'] is not None:
        grant['support'] = dict(enabled=support)
        if support:
            grant['support'].update(moved_before=True,normal=[deepcopy(op),deepcopy(op)])
            if e['support']['leap']:
                grant['support']['leap'] = [deepcopy(op),deepcopy(op)]
    e['extra_actions'] = dict(assume_order_independent_operands=True,assume_required_normal_cost=True,grants=[grant])
    return args


def test_cast_grant_cost_and_immutable():
    args = with_grant(setup(support=False))
    for unit in args[-1]['units']:
        if unit['doll_id']==1052:
            for sk in unit['skills']:
                if sk['skill_id']==10520401:
                    sk['cost']=2
    before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths'])==1
    for p in m['paths']:
        actions=p['actions']
        assert len(actions)==4
        grant=next(i for i,a in enumerate(actions) if a['granted_extra_slot_case_ids']==[21])
        extra=next(i for i,a in enumerate(actions) if a['consumed_extra_slot_case_id']==21)
        assert grant<extra and actions[extra]['hits'][0]['hit_source']=='hypothetical_extra_action'
        assert p['projected_resources'][1052]['points'] == 2
        receipt_ledger(p)
    assert args==before


def test_no_kill_no_grant():
    args=with_grant(setup(support=False),trigger='direct_target_killed')
    m=model(scenario(*args))
    assert m['complete']
    assert all(len(p['actions'])==3 and all(not a['granted_extra_slot_case_ids'] for a in p['actions']) for p in m['paths'])


def test_kill_grants_on_surviving_other_target():
    args=with_grant(multi(),target=2,trigger='direct_target_killed')
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        extra=next(a for a in p['actions'] if a['action_kind']=='extra')
        assert extra['hits'][0]['target_id']==2
        assert p['projected_targets'][1]['hp']==0
        receipt_ledger(p)


def test_grant_with_support_and_leap():
    args=with_grant(setup(leap=True),support=True)
    for rule in args[-1]['support']['rules']:
        rule['enabled']=False
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        extra=next(a for a in p['actions'] if a['action_kind']=='extra')
        assert [h['case_id'] for h in extra['hits']]==[21,221]
        assert extra['peritya_support']['used_after']==3
        receipt_ledger(p)


def test_preview_only_and_trace():
    args=with_grant(setup(support=False))
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_extra_action'}))
    assert w.plan['total_requested_runs']==0
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in c['states'])==1
        for s in c['states']:
            assert any(a['consumed']==21 for a in s['extra_action_trace']['actions'])
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_extra_action'},assume_receipt_counter_matches=True)


@pytest.mark.parametrize('mutation',['unconfirmed','trigger','unknown_skill','target','duplicate','bad_operands','unsupported','missing_support'])
def test_invalid_grants(mutation):
    args=with_grant(setup(support=mutation=='missing_support'))
    e=args[-1]['extra_actions']; g=e['grants'][0]
    if mutation=='unconfirmed': e['assume_required_normal_cost']=False
    elif mutation=='trigger': g['trigger']='ultimate_recast'
    elif mutation=='unknown_skill': g['skill_id']=999
    elif mutation=='target': g['target_id']=2
    elif mutation=='duplicate': e['grants'].append(deepcopy(g))
    elif mutation=='bad_operands': g['operands'].pop()
    elif mutation=='unsupported': g['support']=dict(enabled=False)
    elif mutation=='missing_support': g['support']=None
    with pytest.raises(ValueError): scenario(*args)


def test_template_is_unconfirmed():
    args=setup(support=False); args[-1]['extra_actions']=extra_action_template()
    with pytest.raises(ValueError): scenario(*args)


def test_critical_kill_grant_probability():
    args=with_grant(multi(hp=100000),target=2,trigger='direct_target_killed')
    r,rows,turns,e=args
    rows[0]['crit_rate_percent']='25'
    e['sequence_token']=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=2)['sequence_token']
    initial=model(scenario(*args))
    critical_hp=max(h['predicted_damage'] for p in initial['paths'] for a in p['actions'] for h in a['hits'] if h['case_id']==1)
    for row in rows:
        row['hp']=str(critical_hp)
    e['sequence_token']=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=2)['sequence_token']
    m=model(scenario(*args))
    assert m['complete']
    masses={}
    for p in m['paths']:
        consumed=any(a['consumed_extra_slot_case_id']==21 for a in p['actions'])
        masses[consumed]=masses.get(consumed,Fraction(0))+Fraction(p['probability'])
        receipt_ledger(p)
    assert masses=={False:Fraction(3,4),True:Fraction(1,4)}


@pytest.mark.parametrize('constraint',['cost','cooldown'])
def test_unaffordable_repeat_never_returns_complete(constraint):
    args=with_grant(setup(support=False))
    skill=next(s for u in args[-1]['units'] if u['doll_id']==1052 for s in u['skills'] if s['skill_id']==10520401)
    skill[constraint]=4 if constraint=='cost' else 2
    m=model(scenario(*args))
    assert not m['complete'] and Fraction(m['blocked_probability'])==1


def test_preview_only_cannot_be_relabelled_confirmed():
    from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
    from gfl2tool.services.doll_combat.acid_dummy_effect_editor import build_effect_sequence
    e=build_effect_sequence(*with_grant(setup(support=False)),confirm_fixed_sequence=True)
    assert not e['protocol']['coverage_confirmed']
    e['protocol']['coverage_confirmed']=True
    with pytest.raises(ValueError,match='추가 행동'):
        prepare_acid_dummy_plan(protocol=e['protocol'],scenario=e['scenario'])


def test_fallback_conflict():
    from test_combat_acid_dummy_fallback import configured
    args=with_grant(configured(),target=2)
    with pytest.raises(ValueError,match='함께 사용 불가'):
        scenario(*args)


def test_cooldown_reduction_legitimately_enables_repeat():
    args=with_grant(setup(support=False))
    skill=next(s for u in args[-1]['units'] if u['doll_id']==1052 for s in u['skills'] if s['skill_id']==10520401)
    skill['cooldown']=1
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        casts=[a for a in p['actions'] if a['skill_id']==10520401]
        assert len(casts)==2
        assert all(a['skill_selection']['resources_before'][1052]['cooldowns'][10520401]==0 for a in casts)
        assert any(event['cooldown_before']==1 and event['cooldown_after']==0
                   for a in p['actions'] for event in a['klukai_resource']['events'])


def test_early_terminal_preserves_granted_unspent_slot():
    args=with_grant(setup(support=False))
    r,rows,turns,e=args
    for row in rows:
        row['hp']='1'
    e['sequence_token']=effect_template(r,rows,turns,support=False,acid=True)['sequence_token']
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        assert len(p['actions'])==1
        assert p['actions'][0]['granted_extra_slot_case_ids']==[21]
        assert p['unspent_extra_slot_case_ids']==[21]
        receipt_ledger(p)
